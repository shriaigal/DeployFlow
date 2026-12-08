
import ipaddress
import json
import os
import re
import socket
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

import httpx
import redis
from sqlalchemy import and_, select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import (
    ApiEndpoint,
    DeploymentEnvironment,
    HealthCheck,
    MonitoringMetric,
    Project,
)
from app.workers.celery_app import celery_app


REQUEST_TIMEOUT_SECONDS = 8

# Ports that must never be probed by the monitoring collector.
BLOCKED_PORTS = {5432, 6379, 2379, 2380, 8765, 3306, 27017}


def validate_public_target(base_url: str) -> str:
    """
    Only allow HTTP(S) targets whose DNS addresses are globally routable.
    Private, loopback, link-local and reserved destinations are rejected.
    """
    parsed = urlsplit(base_url)

    if parsed.scheme not in ("http", "https"):
        raise ValueError("Only HTTP and HTTPS targets are supported.")

    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Invalid monitoring target.")

    if parsed.query or parsed.fragment:
        raise ValueError("Target URL cannot contain a query or fragment.")

    if parsed.path not in ("", "/"):
        raise ValueError("Configure the application origin, not a URL path.")

    hostname = parsed.hostname

    try:
        addresses = {
            item[4][0]
            for item in socket.getaddrinfo(
                hostname,
                parsed.port or (443 if parsed.scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
        }
    except socket.gaierror:
        raise ValueError("Target hostname could not be resolved.") from None

    if not addresses:
        raise ValueError("Target hostname has no resolved addresses.")

    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise ValueError("Private or internal network targets are blocked.")

    return urlunsplit((
        parsed.scheme,
        parsed.netloc,
        "",
        "",
        "",
    ))


def validate_local_target(base_url: str) -> str:
    """
    Validate a local Docker deployment target.
    Allows localhost and deployflow-app-* container names.
    Blocks dangerous internal service ports.
    """
    parsed = urlsplit(base_url)

    if parsed.scheme not in ("http", "https"):
        raise ValueError("Only HTTP and HTTPS targets are supported.")

    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Invalid monitoring target.")

    hostname = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    if port in BLOCKED_PORTS:
        raise ValueError(f"Port {port} is blocked for monitoring targets.")

    return urlunsplit((
        parsed.scheme,
        parsed.netloc,
        "",
        "",
        "",
    ))


def _is_local_target(base_url: str) -> bool:
    """Check if a URL points to a local Docker deployment."""
    try:
        parsed = urlsplit(base_url)
        hostname = parsed.hostname or ""
        return (
            hostname in ("localhost", "127.0.0.1", "0.0.0.0", "host.docker.internal")
            or hostname.startswith("deployflow-app-")
        )
    except Exception:
        return False


def _resolve_target_for_container(base_url: str) -> str:
    """
    If running inside a Docker container and target points to localhost/127.0.0.1,
    translate to host.docker.internal so the containerized monitoring worker
    can reach the host-mapped port.
    """
    parsed = urlsplit(base_url)
    if parsed.hostname in ("localhost", "127.0.0.1", "0.0.0.0"):
        host_netloc = f"host.docker.internal:{parsed.port}" if parsed.port else "host.docker.internal"
        return urlunsplit((parsed.scheme, host_netloc, parsed.path, parsed.query, parsed.fragment))
    return base_url


def validate_target(base_url: str) -> str:
    """Validate a monitoring target URL, allowing local Docker targets."""
    if _is_local_target(base_url):
        return validate_local_target(base_url)
    return validate_public_target(base_url)


def check_endpoint(base_url: str, endpoint: ApiEndpoint) -> HealthCheck:
    checked_at = datetime.now(timezone.utc)
    status_code = None
    response_ms = None
    error = None
    ok = False

    try:
        safe_base = validate_target(base_url)
        internal_base = _resolve_target_for_container(safe_base)
        parsed = urlsplit(internal_base)

        target_url = urlunsplit((
            parsed.scheme,
            parsed.netloc,
            endpoint.path,
            "",
            "",
        ))

        started = time.perf_counter()

        with httpx.Client(
            timeout=REQUEST_TIMEOUT_SECONDS,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = client.request(endpoint.method, target_url)

        response_ms = round((time.perf_counter() - started) * 1000, 2)
        status_code = response.status_code
        ok = status_code < 500

        if not ok:
            error = f"Application returned HTTP {status_code}."

    except (ValueError, httpx.RequestError) as exc:
        error = str(exc)[:1000] or exc.__class__.__name__

    return HealthCheck(
        project_id=endpoint.project_id,
        endpoint_id=endpoint.id,
        ok=ok,
        status_code=status_code,
        response_ms=response_ms,
        error=error,
        checked_at=checked_at,
    )


def _is_due(last_checked, interval_seconds: int, now: datetime) -> bool:
    if last_checked is None:
        return True

    if last_checked.tzinfo is None:
        last_checked = last_checked.replace(tzinfo=timezone.utc)

    return now >= last_checked + timedelta(seconds=interval_seconds)


def run_collector_with_lock():
    settings = get_settings()

    client = redis.Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=5,
        socket_timeout=5,
    )

    lock = client.lock(
        "deployflow:monitoring:collector",
        timeout=600,
        blocking=False,
    )

    try:
        if not lock.acquire():
            return {"checked": 0, "skipped": 0, "reason": "collector_already_running"}

        try:
            return _collect_due_health_checks()
        finally:
            lock.release()
    finally:
        client.close()


def _collect_due_health_checks():
    now = datetime.now(timezone.utc)
    checked = 0
    skipped = 0

    with SessionLocal() as db:
        targets = db.execute(
            select(
                ApiEndpoint,
                DeploymentEnvironment.public_url,
            )
            .join(Project, Project.id == ApiEndpoint.project_id)
            .join(
                DeploymentEnvironment,
                and_(
                    DeploymentEnvironment.project_id == Project.id,
                    DeploymentEnvironment.name == Project.environment,
                ),
            )
            .where(
                ApiEndpoint.enabled.is_(True),
                DeploymentEnvironment.public_url.is_not(None),
            )
        ).all()

        for endpoint, base_url in targets:
            latest = db.scalar(
                select(HealthCheck)
                .where(HealthCheck.endpoint_id == endpoint.id)
                .order_by(HealthCheck.checked_at.desc())
                .limit(1)
            )

            if not _is_due(
                latest.checked_at if latest else None,
                endpoint.interval_seconds,
                now,
            ):
                skipped += 1
                continue

            result = check_endpoint(base_url, endpoint)
            db.add(result)
            checked += 1

        db.commit()

    return {
        "checked": checked,
        "skipped": skipped,
    }


@celery_app.task(
    name="app.workers.monitoring_tasks.collect_due_health_checks"
)
def collect_due_health_checks():
    return run_collector_with_lock()


# --------------------------------------------------
# CONTAINER METRICS COLLECTOR
# --------------------------------------------------

def _parse_docker_percent(value: str) -> float | None:
    """Parse '0.15%' -> 0.15"""
    try:
        return float(value.strip().rstrip("%"))
    except (ValueError, TypeError, AttributeError):
        return None


def _parse_docker_bytes(value: str) -> float | None:
    """Parse '1.5MiB' -> bytes as float."""
    try:
        value = value.strip()
        multipliers = {
            "B": 1, "kB": 1000, "KB": 1000,
            "KiB": 1024, "MiB": 1048576, "MB": 1000000,
            "GiB": 1073741824, "GB": 1000000000,
        }
        for suffix, mult in sorted(multipliers.items(), key=lambda x: -len(x[0])):
            if value.endswith(suffix):
                return float(value[:-len(suffix)].strip()) * mult
        return float(value)
    except (ValueError, TypeError, AttributeError):
        return None


def _parse_net_io(net_io_str: str) -> tuple[float | None, float | None]:
    """Parse '1.5kB / 2.3MB' -> (rx_bytes, tx_bytes)."""
    try:
        parts = net_io_str.split("/")
        if len(parts) == 2:
            return _parse_docker_bytes(parts[0]), _parse_docker_bytes(parts[1])
    except Exception:
        pass
    return None, None


def _parse_mem_usage(mem_str: str) -> tuple[float | None, float | None]:
    """Parse '15.2MiB / 256MiB' -> (used_bytes, total_bytes)."""
    try:
        parts = mem_str.split("/")
        if len(parts) == 2:
            return _parse_docker_bytes(parts[0]), _parse_docker_bytes(parts[1])
    except Exception:
        pass
    return None, None


def _fetch_runner_container_stats(runner_url: str, runner_token: str,
                                   deployment_id: str) -> dict | None:
    """Call the runner agent /container-stats endpoint."""
    try:
        req = Request(
            f"{runner_url}/container-stats?deployment_id={deployment_id}",
            headers={"Authorization": f"Bearer {runner_token}"},
            method="GET",
        )
        with urlopen(req, timeout=10) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception:
        pass
    return None


def _collect_metrics_with_lock():
    settings = get_settings()

    client = redis.Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=5,
        socket_timeout=5,
    )

    lock = client.lock(
        "deployflow:monitoring:metrics-collector",
        timeout=120,
        blocking=False,
    )

    try:
        if not lock.acquire():
            return {"collected": 0, "reason": "already_running"}
        try:
            return _do_collect_metrics()
        finally:
            lock.release()
    finally:
        client.close()


def _do_collect_metrics():
    runner_url = os.getenv("RUNNER_AGENT_URL", "").rstrip("/")
    runner_token = os.getenv("RUNNER_AGENT_TOKEN", "")

    if not runner_url or not runner_token:
        return {"collected": 0, "error": "Runner agent not configured"}

    collected = 0

    with SessionLocal() as db:
        # Find all projects with deployed containers.
        envs = db.scalars(
            select(DeploymentEnvironment).where(
                DeploymentEnvironment.container_id.is_not(None),
            )
        ).all()

        for env in envs:
            try:
                # Use the container_id stored in the environment record
                # as the deployment_id label to find the container.
                # Actually, we need to find deployment_id. The container
                # was labelled with deployment_id. We stored container_id
                # (the Docker container hash), but container-stats searches
                # by deployment_id label. We need to query differently.
                # Let's look up the latest deployment for this project.
                from app.models import Deployment
                latest_dep = db.scalar(
                    select(Deployment).where(
                        Deployment.project_id == env.project_id,
                        Deployment.status == "successful",
                    ).order_by(Deployment.version.desc()).limit(1)
                )

                if not latest_dep:
                    continue

                stats = _fetch_runner_container_stats(
                    runner_url, runner_token, str(latest_dep.id)
                )

                if not stats or stats.get("status") != "success":
                    # Record container_up = 0
                    db.add(MonitoringMetric(
                        project_id=env.project_id,
                        metric_name="container_up",
                        value=0.0,
                    ))
                    collected += 1
                    continue

                # Parse CPU
                cpu = _parse_docker_percent(stats.get("cpu_percent", ""))
                if cpu is not None:
                    db.add(MonitoringMetric(
                        project_id=env.project_id,
                        metric_name="cpu_percent",
                        value=cpu,
                    ))
                    collected += 1

                # Parse memory
                mem_used, mem_total = _parse_mem_usage(
                    stats.get("mem_usage", "")
                )
                if mem_used is not None and mem_total and mem_total > 0:
                    mem_pct = round(100.0 * mem_used / mem_total, 2)
                    db.add(MonitoringMetric(
                        project_id=env.project_id,
                        metric_name="memory_percent",
                        value=mem_pct,
                    ))
                    collected += 1

                # Parse network
                rx, tx = _parse_net_io(stats.get("net_io", ""))
                if rx is not None:
                    db.add(MonitoringMetric(
                        project_id=env.project_id,
                        metric_name="network_rx_bytes",
                        value=rx,
                    ))
                    collected += 1
                if tx is not None:
                    db.add(MonitoringMetric(
                        project_id=env.project_id,
                        metric_name="network_tx_bytes",
                        value=tx,
                    ))
                    collected += 1

                # Container is up
                db.add(MonitoringMetric(
                    project_id=env.project_id,
                    metric_name="container_up",
                    value=1.0,
                ))
                collected += 1

            except Exception:
                pass

        db.commit()

    return {"collected": collected}


@celery_app.task(
    name="app.workers.monitoring_tasks.collect_container_metrics"
)
def collect_container_metrics():
    return _collect_metrics_with_lock()
