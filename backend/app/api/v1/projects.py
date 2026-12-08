import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_project
from app.core.config import get_settings
from app.core.db import get_db
from app.models import Project, Repository, User
from app.schemas.common import Page
from app.schemas.projects import ProjectCreate, ProjectOut, ProjectUpdate, RepositoryOut
from app.services.appstatus import latest_deployment, status_of
from app.services.audit import audit

router = APIRouter(prefix="/projects", tags=["projects"])


def to_out(db: Session, p: Project) -> ProjectOut:
    out = ProjectOut.model_validate(p)
    dep = latest_deployment(db, p.id)
    out.app_status = status_of(db, dep)
    if dep:
        out.latest_deployment_id, out.latest_deployment_version = dep.id, dep.version
    repo = db.scalar(select(Repository).where(Repository.project_id == p.id))
    if repo:
        out.repository = RepositoryOut.model_validate(repo)
    return out


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectCreate, request: Request, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    p = Project(user_id=user.id, name=body.name, description=body.description, source_type="github", status="created",
                environment=body.environment, detected_framework=body.framework)
    db.add(p)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have a project with that name")
    r = body.repository
    # connection_status stays 'unlinked' until the GitHub App flow (Stage 2) verifies access.
    db.add(Repository(project_id=p.id, owner=r.owner, name=r.name, branch=r.branch,
                      url=f"https://github.com/{r.owner}/{r.name}", connection_status="unlinked"))
    audit(db, user.id, "project.create", "project", p.id, request.client.host if request.client else None)
    db.commit()
    return to_out(db, p)


@router.get("", response_model=Page[ProjectOut])
def list_projects(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), status_: str | None = Query(None, alias="status"),
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(Project).where(Project.user_id == user.id)
    if status_:
        q = q.where(Project.status == status_)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Project.created_at.desc()).limit(limit).offset(offset)).all()
    return Page(items=[to_out(db, p) for p in rows], total=total, limit=limit, offset=offset)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return to_out(db, get_owned_project(db, user, project_id))


@router.put("/{project_id}", response_model=ProjectOut)
def update_project(project_id: uuid.UUID, body: ProjectUpdate, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    p = get_owned_project(db, user, project_id)
    if body.name is not None:
        p.name = body.name
    if body.description is not None:
        p.description = body.description
    if body.environment is not None:
        p.environment = body.environment
    if body.framework is not None:
        p.detected_framework = body.framework
        if p.status == "needs_configuration":  # the user supplied what analysis could not determine
            p.status = "ready"
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have a project with that name")
    return to_out(db, p)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: uuid.UUID, request: Request, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    p = get_owned_project(db, user, project_id)
    ws = p.workspace_path
    audit(db, user.id, "project.delete", "project", p.id, request.client.host if request.client else None)
    db.delete(p)
    db.commit()
    if ws:
        base = Path(get_settings().storage_dir).resolve()
        target = Path(ws).resolve()
        if base in target.parents:  # only ever delete inside the storage dir
            shutil.rmtree(target, ignore_errors=True)
    return Response(status_code=204)


@router.get("/{project_id}/plan")
def get_project_plan(project_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(db, user, project_id)
    if p.build_plan:
        return p.build_plan
    if p.workspace_path and Path(p.workspace_path).is_dir():
        from app.services.analyzer import analyze
        res = analyze(Path(p.workspace_path))
        p.build_plan = res.get("build_plan", res)
        db.commit()
        return p.build_plan
    return {"status": "unsupported", "notes": ["No build plan available yet. Upload project source code."]}


@router.put("/{project_id}/plan")
def update_project_plan(project_id: uuid.UUID, body: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_owned_project(db, user, project_id)
    current = dict(p.build_plan or {})
    current.update(body)
    p.build_plan = current
    if "skip_tests" in body:
        p.skip_tests = bool(body["skip_tests"])
    db.commit()
    return p.build_plan
