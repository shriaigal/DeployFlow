import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_project
from app.core.db import get_db
from app.models import BuildLog, Deployment, DeploymentEnvironment, DeploymentStage, User
from app.schemas.common import DeploymentCreate, DeploymentOut, LogOut, Page, StageOut
from app.services.deployments import create_deployment
from app.workers.tasks import process_deployment
router = APIRouter(prefix="/deployments", tags=["deployments"])


def _owned(db: Session, user: User, dep_id: uuid.UUID) -> Deployment:
    dep = db.get(Deployment, dep_id)
    if not dep or dep.user_id != user.id:
        raise HTTPException(404, "Deployment not found")
    return dep


def _out(db: Session, dep: Deployment) -> DeploymentOut:
    stages = db.scalars(select(DeploymentStage).where(DeploymentStage.deployment_id == dep.id)
                        .order_by(DeploymentStage.position)).all()
    out = DeploymentOut.model_validate(dep)
    out.stages = [StageOut.model_validate(x) for x in stages]
    env = db.scalar(select(DeploymentEnvironment).where(DeploymentEnvironment.project_id == dep.project_id))
    if env and env.public_url:
        out.public_url = env.public_url
    return out


@router.post("", response_model=DeploymentOut, status_code=202)
def trigger(body: DeploymentCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = get_owned_project(db, user, body.project_id)
    if project.status in ("uploading",):
        raise HTTPException(409, "Project upload is still in progress. Please wait.")
    if project.status == "needs_configuration":
        raise HTTPException(409, "Project needs configuration before deployment")
    if project.status != "ready":
        project.status = "ready"
        db.flush()

    dep = create_deployment(db, project, "manual")
    db.commit()
    db.refresh(dep)

    process_deployment.delay(str(dep.id))

    return _out(db, dep)


@router.get("", response_model=Page[DeploymentOut])
def list_deployments(project_id: uuid.UUID | None = None, limit: int = Query(20, ge=1, le=100),
                     offset: int = Query(0, ge=0), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(Deployment).where(Deployment.user_id == user.id)
    if project_id:
        q = q.where(Deployment.project_id == project_id)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Deployment.created_at.desc()).limit(limit).offset(offset)).all()
    return Page(items=[_out(db, d) for d in rows], total=total, limit=limit, offset=offset)


@router.get("/{deployment_id}", response_model=DeploymentOut)
def get_deployment(deployment_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _out(db, _owned(db, user, deployment_id))


@router.get("/{deployment_id}/logs", response_model=list[LogOut])
def logs(deployment_id: uuid.UUID, level: str | None = None, user: User = Depends(get_current_user),
         db: Session = Depends(get_db)):
    dep = _owned(db, user, deployment_id)
    q = select(BuildLog).where(BuildLog.deployment_id == dep.id)
    if level:
        q = q.where(BuildLog.level == level.upper())
    return db.scalars(q.order_by(BuildLog.created_at)).all()


@router.post("/{deployment_id}/rollback", status_code=202)
def rollback(deployment_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    dep = _owned(db, user, deployment_id)

    if dep.status != "successful":
        raise HTTPException(409, "Only a successful deployment can be rolled back")

    # Find the project
    from app.models import Project
    project = db.get(Project, dep.project_id)
    if not project:
        raise HTTPException(404, "Project not found")

    # Create a new deployment with rollback trigger
    new_dep = create_deployment(db, project, "rollback", commit_sha=dep.commit_sha)
    db.commit()
    db.refresh(new_dep)

    process_deployment.delay(str(new_dep.id))

    return _out(db, new_dep)
