from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import Integer, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models import (Deployment, HealthCheck, MonitoringMetric, Notification, Project, SecurityReport, User)
from app.services.appstatus import latest_deployment, status_of

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _avg_latest(db: Session, project_ids: list, name: str):
    vals = []
    for pid in project_ids:
        v = db.scalar(select(MonitoringMetric.value).where(MonitoringMetric.project_id == pid,
                      MonitoringMetric.metric_name == name).order_by(MonitoringMetric.recorded_at.desc()).limit(1))
        if v is not None:
            vals.append(v)
    return round(sum(vals) / len(vals), 1) if vals else None


@router.get("/summary")
def summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    projects = db.scalars(select(Project).where(Project.user_id == user.id)).all()
    pids = [p.id for p in projects]
    counts = dict(db.execute(select(Deployment.status, func.count()).where(Deployment.user_id == user.id)
                             .group_by(Deployment.status)).all())
    statuses = [status_of(db, latest_deployment(db, p.id)) for p in projects]

    since = datetime.now(timezone.utc) - timedelta(days=14)
    per_day: dict[str, dict[str, int]] = defaultdict(lambda: {"successful": 0, "failed": 0, "other": 0})
    for status_, created in db.execute(select(Deployment.status, Deployment.created_at)
                                       .where(Deployment.user_id == user.id, Deployment.created_at >= since)):
        key = created.date().isoformat()
        per_day[key]["successful" if status_ == "successful" else "failed" if status_ == "failed" else "other"] += 1

    names = {p.id: p.name for p in projects}
    recent = db.scalars(select(Deployment).where(Deployment.user_id == user.id)
                        .order_by(Deployment.created_at.desc()).limit(6)).all()

    total_checks = ok_checks = 0
    if pids:
        day = datetime.now(timezone.utc) - timedelta(hours=24)
        total_checks, ok_checks = db.execute(select(func.count(), func.coalesce(func.sum(HealthCheck.ok.cast(Integer)), 0))
                                             .where(HealthCheck.project_id.in_(pids), HealthCheck.checked_at >= day)).one()

    sec = {"critical": 0, "high": 0, "medium": 0, "low": 0, "scanned_projects": 0}
    for pid in pids:
        r = db.scalar(select(SecurityReport).join(Deployment, Deployment.id == SecurityReport.deployment_id)
                      .where(Deployment.project_id == pid).order_by(SecurityReport.created_at.desc()).limit(1))
        if r:
            sec["scanned_projects"] += 1
            for k in ("critical", "high", "medium", "low"):
                sec[k] += getattr(r, k)

    notes = db.scalars(select(Notification).where(Notification.user_id == user.id)
                       .order_by(Notification.created_at.desc()).limit(5)).all()
    return {
        "applications": {"total": len(projects), "running": statuses.count("running"),
                         "by_status": {s: statuses.count(s) for s in set(statuses)}},
        "deployments": {"total": sum(counts.values()), "successful": counts.get("successful", 0),
                        "failed": counts.get("failed", 0), "queued": counts.get("queued", 0),
                        "running": counts.get("running", 0)},
        "deployments_per_day": [{"date": d, **v} for d, v in sorted(per_day.items())],
        "recent_deployments": [{"id": d.id, "project_id": d.project_id, "project_name": names.get(d.project_id, "?"),
                                "version": d.version, "status": d.status, "trigger": d.trigger,
                                "created_at": d.created_at} for d in recent],
        "recent_notifications": [{"id": n.id, "title": n.title, "type": n.type, "created_at": n.created_at,
                                  "is_read": n.is_read} for n in notes],
        # None means "no data collected" - the UI must show an unavailable state, never 0.
        "uptime_percent_24h": round(100 * ok_checks / total_checks, 2) if total_checks else None,
        "cpu_percent": _avg_latest(db, pids, "cpu_percent"),
        "memory_percent": _avg_latest(db, pids, "memory_percent"),
        "security": sec,
    }
