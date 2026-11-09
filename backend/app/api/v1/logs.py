import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models import AuditLog, BuildLog, Deployment, Project, User
from app.schemas.common import Page

router = APIRouter(prefix="/logs", tags=["logs"])


@router.get("")
def list_logs(source: str | None = Query(None, description="comma list: build,jenkins,docker,app,deploy"),
              level: str | None = None, q: str | None = Query(None, max_length=200), project_id: uuid.UUID | None = None,
              deployment_id: uuid.UUID | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
              user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    base = (select(BuildLog, Deployment.project_id, Deployment.version, Project.name)
            .join(Deployment, Deployment.id == BuildLog.deployment_id)
            .join(Project, Project.id == Deployment.project_id)
            .where(Deployment.user_id == user.id))
    if source:
        base = base.where(BuildLog.source.in_(source.split(",")))
    if level:
        base = base.where(BuildLog.level.in_([x.strip().upper() for x in level.split(",")]))
    if q:
        base = base.where(BuildLog.message.ilike("%" + q.replace("%", r"\%").replace("_", r"\_") + "%", escape="\\"))
    if project_id:
        base = base.where(Deployment.project_id == project_id)
    if deployment_id:
        base = base.where(BuildLog.deployment_id == deployment_id)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.execute(base.order_by(BuildLog.created_at.desc()).limit(limit).offset(offset)).all()
    items = [{"id": l.id, "created_at": l.created_at, "deployment_id": l.deployment_id, "project_id": pid,
              "project_name": name, "version": ver, "stage": l.stage, "source": l.source, "level": l.level,
              "message": l.message} for l, pid, ver, name in rows]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/system")
def system_logs(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The user's own audit trail (secret values are never stored in it)."""
    base = select(AuditLog).where(AuditLog.user_id == user.id)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.scalars(base.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)).all()
    return {"items": [{"id": r.id, "created_at": r.created_at, "action": r.action, "resource_type": r.resource_type,
                       "resource_id": r.resource_id, "ip_address": r.ip_address, "meta": r.meta} for r in rows],
            "total": total, "limit": limit, "offset": offset}
