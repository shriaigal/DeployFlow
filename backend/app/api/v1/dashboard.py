
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import Integer, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models import (
    Deployment,
    HealthCheck,
    MonitoringMetric,
    Notification,
    Project,
    SecurityReport,
    User,
)
from app.services.appstatus import latest_deployment, status_of

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _avg_latest(db: Session, project_ids: list, name: str):
    """Return the average of the latest metric for each project."""
    if not project_ids:
        return None

    values = []

    for project_id in project_ids:
        value = db.scalar(
            select(MonitoringMetric.value)
            .where(
                MonitoringMetric.project_id == project_id,
                MonitoringMetric.metric_name == name,
            )
            .order_by(MonitoringMetric.recorded_at.desc())
            .limit(1)
        )

        if value is not None:
            values.append(value)

    return round(sum(values) / len(values), 1) if values else None


@router.get("/summary")
def summary(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # -------------------------------------------------
    # APPLICATIONS
    # -------------------------------------------------

    projects = db.scalars(
        select(Project).where(Project.user_id == user.id)
    ).all()

    project_ids = [project.id for project in projects]

    application_statuses = [
        status_of(db, latest_deployment(db, project.id))
        for project in projects
    ]

    application_status_counts = {
        status: application_statuses.count(status)
        for status in set(application_statuses)
    }

    # -------------------------------------------------
    # DEPLOYMENT COUNTS
    # -------------------------------------------------

    deployment_counts = dict(
        db.execute(
            select(Deployment.status, func.count())
            .where(Deployment.user_id == user.id)
            .group_by(Deployment.status)
        ).all()
    )

    total_deployments = sum(deployment_counts.values())

    # -------------------------------------------------
    # DEPLOYMENT HISTORY - LAST 14 DAYS
    # -------------------------------------------------

    since = datetime.now(timezone.utc) - timedelta(days=14)

    per_day = defaultdict(
        lambda: {
            "built": 0,
            "successful": 0,
            "failed": 0,
            "other": 0,
        }
    )

    deployment_history = db.execute(
        select(Deployment.status, Deployment.created_at)
        .where(
            Deployment.user_id == user.id,
            Deployment.created_at >= since,
        )
    ).all()

    for deployment_status, created_at in deployment_history:
        date_key = created_at.date().isoformat()

        if deployment_status in ("built", "successful", "failed"):
            per_day[date_key][deployment_status] += 1
        else:
            per_day[date_key]["other"] += 1

    deployments_per_day = [
        {"date": date, **values}
        for date, values in sorted(per_day.items())
    ]

    # -------------------------------------------------
    # RECENT DEPLOYMENTS
    # -------------------------------------------------

    project_names = {
        project.id: project.name
        for project in projects
    }

    recent_deployments = db.scalars(
        select(Deployment)
        .where(Deployment.user_id == user.id)
        .order_by(Deployment.created_at.desc())
        .limit(6)
    ).all()

    recent_deployment_data = [
        {
            "id": deployment.id,
            "project_id": deployment.project_id,
            "project_name": project_names.get(
                deployment.project_id, "Unknown"
            ),
            "version": deployment.version,
            "status": deployment.status,
            "trigger": deployment.trigger,
            "created_at": deployment.created_at,
        }
        for deployment in recent_deployments
    ]

    # -------------------------------------------------
    # UPTIME - LAST 24 HOURS
    # -------------------------------------------------

    total_checks = 0
    successful_checks = 0

    if project_ids:
        last_24_hours = datetime.now(timezone.utc) - timedelta(hours=24)

        total_checks, successful_checks = db.execute(
            select(
                func.count(),
                func.coalesce(
                    func.sum(HealthCheck.ok.cast(Integer)), 0
                ),
            ).where(
                HealthCheck.project_id.in_(project_ids),
                HealthCheck.checked_at >= last_24_hours,
            )
        ).one()

    uptime_percent = (
        round(100 * successful_checks / total_checks, 2)
        if total_checks
        else None
    )

    # -------------------------------------------------
    # CPU AND MEMORY METRICS
    # -------------------------------------------------

    cpu_percent = _avg_latest(
        db, project_ids, "cpu_percent"
    )

    memory_percent = _avg_latest(
        db, project_ids, "memory_percent"
    )

    # -------------------------------------------------
    # SECURITY FINDINGS
    # Latest security report for each project
    # -------------------------------------------------

    security = {
        "critical": 0,
        "high": 0,
        "medium": 0,
        "low": 0,
        "scanned_projects": 0,
    }

    for project_id in project_ids:
        report = db.scalar(
            select(SecurityReport)
            .join(
                Deployment,
                Deployment.id == SecurityReport.deployment_id,
            )
            .where(Deployment.project_id == project_id)
            .order_by(SecurityReport.created_at.desc())
            .limit(1)
        )

        if report:
            security["scanned_projects"] += 1

            security["critical"] += report.critical
            security["high"] += report.high
            security["medium"] += report.medium
            security["low"] += report.low

    # -------------------------------------------------
    # RECENT NOTIFICATIONS
    # -------------------------------------------------

    notifications = db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(5)
    ).all()

    recent_notifications = [
        {
            "id": notification.id,
            "title": notification.title,
            "type": notification.type,
            "created_at": notification.created_at,
            "is_read": notification.is_read,
        }
        for notification in notifications
    ]

    # -------------------------------------------------
    # DASHBOARD RESPONSE
    # -------------------------------------------------

    return {
        "applications": {
            "total": len(projects),
            "running": application_statuses.count("running"),
            "by_status": application_status_counts,
        },

        "deployments": {
            "total": total_deployments,
            "built": deployment_counts.get("built", 0),
            "successful": deployment_counts.get("successful", 0),
            "failed": deployment_counts.get("failed", 0),
            "queued": deployment_counts.get("queued", 0),
            "running": deployment_counts.get("running", 0),
        },

        "deployments_per_day": deployments_per_day,

        "recent_deployments": recent_deployment_data,

        "recent_notifications": recent_notifications,

        "uptime_percent_24h": uptime_percent,

        "cpu_percent": cpu_percent,

        "memory_percent": memory_percent,

        "security": security,
    }
