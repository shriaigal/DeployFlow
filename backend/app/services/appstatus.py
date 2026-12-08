from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Deployment, DeploymentStage

DEPLOY_STAGES = {"runtime_deployment", "health_verification", "live_url", "monitoring_registration"}


def latest_deployment(db: Session, project_id):
    return db.scalar(select(Deployment).where(Deployment.project_id == project_id)
                     .order_by(Deployment.version.desc()).limit(1))


def status_of(db: Session, dep: Deployment | None) -> str:
    """Derived from the latest deployment record only. Live container state arrives with the Stage 3 collectors."""
    if dep is None:
        return "not_deployed"
    if dep.status == "queued":
        return "queued"
    if dep.status == "running":
        running = db.scalar(select(DeploymentStage.name).where(DeploymentStage.deployment_id == dep.id,
                                                               DeploymentStage.status == "running"))
        return "deploying" if running in DEPLOY_STAGES else "building"
    if dep.status == "successful":
        return "running"
    if dep.status == "failed":
        return "failed"
    return "stopped"
