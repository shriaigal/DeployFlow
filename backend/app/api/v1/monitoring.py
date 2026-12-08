import re
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit

from app.models import DeploymentEnvironment
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_project
from app.core.db import get_db
from app.models import ApiEndpoint, HealthCheck, MonitoringMetric, Project, User
from app.services.appstatus import latest_deployment, status_of
from app.services.audit import audit

router = APIRouter(prefix="/monitoring", tags=["monitoring"])
PATH_RE = re.compile(r"^/[A-Za-z0-9\-._~%/:@!$&'()*+,;=?]*$")
METRICS = ("cpu_percent", "memory_percent", "disk_percent", "network_rx_bytes", "network_tx_bytes",
           "container_restarts", "container_up", "requests_per_minute", "error_rate_percent")


def _since(hours: int):
    return datetime.now(timezone.utc) - timedelta(hours=hours)


class EndpointIn(BaseModel):
    method: str = "GET"
    path: str = Field(max_length=300)
    interval_seconds: int = Field(default=60, ge=15, le=3600)
    enabled: bool = True

    @field_validator("method")
    @classmethod
    def safe_method(cls, v: str):
        v = v.upper()
        if v not in ("GET", "HEAD"):  # monitoring must never run destructive operations
            raise ValueError("Only GET and HEAD are allowed for health checks")
        return v

    @field_validator("path")
    @classmethod
    def path_ok(cls, v: str):
        if not PATH_RE.match(v) or ".." in v:
            raise ValueError("Path must start with / and contain only URL-safe characters")
        return v


def _stats(db: Session, project_id, endpoint_id=None, hours=24):
    q = select(HealthCheck).where(HealthCheck.project_id == project_id, HealthCheck.checked_at >= _since(hours))
    if endpoint_id:
        q = q.where(HealthCheck.endpoint_id == endpoint_id)
    rows = db.scalars(q.order_by(HealthCheck.checked_at.desc()).limit(5000)).all()
    n = len(rows)
    times = [r.response_ms for r in rows if r.response_ms is not None]
    last = rows[0] if rows else None

    # Extended response time stats
    min_ms = round(min(times), 1) if times else None
    max_ms = round(max(times), 1) if times else None
    avg_ms = round(sum(times) / len(times), 1) if times else None
    sorted_times = sorted(times)
    p95_ms = round(sorted_times[int(len(sorted_times) * 0.95)], 1) if len(sorted_times) >= 2 else avg_ms
    p99_ms = round(sorted_times[int(len(sorted_times) * 0.99)], 1) if len(sorted_times) >= 2 else avg_ms

    ok_count = sum(1 for r in rows if r.ok)
    fail_count = sum(1 for r in rows if not r.ok)

    return {
        "checks": n,
        "failures": fail_count,
        "uptime_percent": round(100 * ok_count / n, 2) if n else None,
        "avg_response_ms": avg_ms,
        "min_response_ms": min_ms,
        "max_response_ms": max_ms,
        "p95_response_ms": p95_ms,
        "p99_response_ms": p99_ms,
        "successful_checks": ok_count,
        "failed_checks": fail_count,
        "last_checked_at": last.checked_at if last else None,
        "last_ok": last.ok if last else None,
        "last_status_code": last.status_code if last else None,
    }, rows


def _ep(db, project, eid) -> ApiEndpoint:
    e = db.get(ApiEndpoint, eid)
    if not e or e.project_id != project.id:
        raise HTTPException(404, "Endpoint not found")
    return e


def _ep_out(e: ApiEndpoint, stats=None):
    return {"id": e.id, "method": e.method, "path": e.path, "interval_seconds": e.interval_seconds,
            "enabled": e.enabled, "stats": stats}


def _container_info(db: Session, project_id, environment: str):
    """Get container info for a project."""
    env = db.scalar(
        select(DeploymentEnvironment).where(
            DeploymentEnvironment.project_id == project_id,
            DeploymentEnvironment.name == environment,
        )
    )
    if not env:
        return None
    return {
        "container_id": env.container_id,
        "container_name": env.container_name,
        "host_port": env.host_port,
        "public_url": env.public_url,
        "container_status": "running" if env.container_id else None,
    }


@router.get("/overview")
def overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = []
    for p in db.scalars(select(Project).where(Project.user_id == user.id).order_by(Project.name)):
        st, _ = _stats(db, p.id)
        container = _container_info(db, p.id, p.environment)
        items.append({
            "project_id": p.id,
            "name": p.name,
            "environment": p.environment,
            "app_status": status_of(db, latest_deployment(db, p.id)),
            "container": container,
            **st,
        })

    has_metrics = db.scalar(select(MonitoringMetric.id).limit(1)) is not None
    note = ("Metric collectors are active and collecting container data."
            if has_metrics
            else "Metric collectors (container stats) are active; data appears after first deployment.")

    return {"projects": items, "collectors": {"note": note}}


@router.get("/projects/{project_id}")
def project_monitoring(project_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(db, user, project_id)
    st, _ = _stats(db, p.id)
    container = _container_info(db, p.id, p.environment)
    return {
        "project_id": p.id,
        "name": p.name,
        "environment": p.environment,
        "app_status": status_of(db, latest_deployment(db, p.id)),
        "container": container,
        **st,
    }


@router.get("/projects/{project_id}/metrics")
def metrics(project_id: uuid.UUID, names: str | None = None, hours: int = Query(24, ge=1, le=168),
            user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(db, user, project_id)
    wanted = [n for n in (names.split(",") if names else METRICS) if n in METRICS]
    series = {}
    for n in wanted:
        rows = db.execute(select(MonitoringMetric.recorded_at, MonitoringMetric.value)
                          .where(MonitoringMetric.project_id == p.id, MonitoringMetric.metric_name == n,
                                 MonitoringMetric.recorded_at >= _since(hours))
                          .order_by(MonitoringMetric.recorded_at).limit(1000)).all()
        series[n] = [{"t": t, "value": v} for t, v in rows]
    return {"hours": hours, "series": series}


@router.get("/projects/{project_id}/health")
def health(project_id: uuid.UUID, hours: int = Query(24, ge=1, le=168), user: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    p = get_owned_project(db, user, project_id)
    st, rows = _stats(db, p.id, hours=hours)
    codes = Counter(str(r.status_code) for r in rows if r.status_code is not None)
    return {**st, "hours": hours, "status_codes": dict(codes),
            "error_rate_percent": round(100 * st["failures"] / st["checks"], 2) if st["checks"] else None,
            "recent": [{"t": r.checked_at, "ok": r.ok, "status_code": r.status_code, "response_ms": r.response_ms,
                        "endpoint_id": r.endpoint_id, "error": r.error} for r in rows[:200]]}


@router.get("/projects/{project_id}/endpoints")
def list_endpoints(project_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(db, user, project_id)
    eps = db.scalars(select(ApiEndpoint).where(ApiEndpoint.project_id == p.id).order_by(ApiEndpoint.path)).all()
    return [_ep_out(e, _stats(db, p.id, e.id)[0]) for e in eps]


@router.post("/projects/{project_id}/endpoints", status_code=201)
def add_endpoint(project_id: uuid.UUID, body: EndpointIn, request: Request, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    p = get_owned_project(db, user, project_id)
    dup = db.scalar(select(ApiEndpoint).where(ApiEndpoint.project_id == p.id, ApiEndpoint.method == body.method,
                                              ApiEndpoint.path == body.path))
    if dup:
        raise HTTPException(409, "That endpoint is already registered")
    e = ApiEndpoint(project_id=p.id, **body.model_dump())
    db.add(e)
    audit(db, user.id, "endpoint.create", "project", p.id, request.client.host if request.client else None)
    db.commit()
    return _ep_out(e)


@router.put("/projects/{project_id}/endpoints/{endpoint_id}")
def edit_endpoint(project_id: uuid.UUID, endpoint_id: uuid.UUID, body: EndpointIn, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    e = _ep(db, get_owned_project(db, user, project_id), endpoint_id)
    for k, v in body.model_dump().items():
        setattr(e, k, v)
    db.commit()
    return _ep_out(e)


@router.delete("/projects/{project_id}/endpoints/{endpoint_id}", status_code=204)
def delete_endpoint(project_id: uuid.UUID, endpoint_id: uuid.UUID, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    e = _ep(db, get_owned_project(db, user, project_id), endpoint_id)
    db.delete(e)
    db.commit()
    return Response(status_code=204)


@router.get("/projects/{project_id}/endpoints/{endpoint_id}/checks")
def endpoint_checks(project_id: uuid.UUID, endpoint_id: uuid.UUID, hours: int = Query(24, ge=1, le=168),
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(db, user, project_id)
    e = _ep(db, p, endpoint_id)
    st, rows = _stats(db, p.id, e.id, hours)
    return {"endpoint": _ep_out(e, st),
            "checks": [{"t": r.checked_at, "ok": r.ok, "status_code": r.status_code, "response_ms": r.response_ms,
                        "error": r.error} for r in reversed(rows[:500])]}


class MonitoringTargetIn(BaseModel):
    public_url: str = Field(min_length=1, max_length=300)


def validate_monitoring_url(value: str) -> str:
    value = value.strip()

    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname

        if parsed.scheme not in ("http", "https"):
            raise ValueError

        if not hostname or parsed.username or parsed.password:
            raise ValueError

        if parsed.query or parsed.fragment:
            raise ValueError

        if parsed.port and not (1 <= parsed.port <= 65535):
            raise ValueError

        # Reject URL paths containing traversal components.
        if ".." in parsed.path.split("/"):
            raise ValueError

        return urlunsplit((
            parsed.scheme.lower(),
            parsed.netloc,
            parsed.path.rstrip("/"),
            "",
            "",
        ))

    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="Enter a valid HTTP or HTTPS application URL."
        ) from None


@router.get("/projects/{project_id}/target")
def get_monitoring_target(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_owned_project(db, user, project_id)

    environment = db.scalar(
        select(DeploymentEnvironment).where(
            DeploymentEnvironment.project_id == project.id,
            DeploymentEnvironment.name == project.environment,
        )
    )

    return {
        "project_id": project.id,
        "environment": project.environment,
        "public_url": environment.public_url if environment else None,
        "configured": bool(environment and environment.public_url),
    }


@router.put("/projects/{project_id}/target")
def update_monitoring_target(
    project_id: uuid.UUID,
    body: MonitoringTargetIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_owned_project(db, user, project_id)

    public_url = validate_monitoring_url(body.public_url)

    environment = db.scalar(
        select(DeploymentEnvironment).where(
            DeploymentEnvironment.project_id == project.id,
            DeploymentEnvironment.name == project.environment,
        )
    )

    if environment is None:
        environment = DeploymentEnvironment(
            project_id=project.id,
            name=project.environment,
        )
        db.add(environment)

    environment.public_url = public_url

    audit(
        db,
        user.id,
        "monitoring.target.update",
        "project",
        project.id,
        request.client.host if request.client else None,
    )

    db.commit()

    return {
        "project_id": project.id,
        "environment": project.environment,
        "public_url": environment.public_url,
        "configured": True,
    }
