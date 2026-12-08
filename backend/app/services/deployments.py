from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Deployment, DeploymentStage, Project

STAGE_NAMES = ["source_checkout", "source_analysis", "dependency_install", "testing", "build",
               "docker_image", "security_scan", "runtime_deployment", "health_verification",
               "live_url", "monitoring_registration"]


def create_deployment(db: Session, project: Project, trigger: str, commit_sha: str | None = None) -> Deployment:
    """Creates a QUEUED deployment with all stages 'pending'.
    Execution (Celery + Jenkins) is Stage 2; nothing here marks a deployment successful."""
    last = db.scalar(select(func.max(Deployment.version)).where(Deployment.project_id == project.id)) or 0
    dep = Deployment(project_id=project.id, user_id=project.user_id, version=last + 1, trigger=trigger,
                     mode=get_settings().deploy_mode, commit_sha=commit_sha, status="queued")
    db.add(dep)
    db.flush()
    for i, name in enumerate(STAGE_NAMES):
        db.add(DeploymentStage(deployment_id=dep.id, position=i, name=name, status="pending"))
    return dep
