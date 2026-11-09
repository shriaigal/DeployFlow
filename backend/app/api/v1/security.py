import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models import Deployment, Project, SecurityReport, User

router = APIRouter(prefix="/security", tags=["security"])


def _item(r: SecurityReport, dep: Deployment, name: str, detail=False):
    d = {"id": r.id, "deployment_id": dep.id, "project_id": dep.project_id, "project_name": name, "version": dep.version,
         "created_at": r.created_at, "critical": r.critical, "high": r.high, "medium": r.medium, "low": r.low,
         "policy_passed": r.policy_passed}
    if detail:
        d["report"] = r.report
    return d


@router.get("/reports")
def list_reports(project_id: uuid.UUID | None = None, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    base = (select(SecurityReport, Deployment, Project.name).join(Deployment, Deployment.id == SecurityReport.deployment_id)
            .join(Project, Project.id == Deployment.project_id).where(Deployment.user_id == user.id))
    if project_id:
        base = base.where(Deployment.project_id == project_id)
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.execute(base.order_by(SecurityReport.created_at.desc()).limit(limit).offset(offset)).all()
    return {"items": [_item(r, d, n) for r, d, n in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/reports/{report_id}")
def get_report(report_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.execute(select(SecurityReport, Deployment, Project.name)
                     .join(Deployment, Deployment.id == SecurityReport.deployment_id)
                     .join(Project, Project.id == Deployment.project_id)
                     .where(SecurityReport.id == report_id, Deployment.user_id == user.id)).first()
    if not row:
        raise HTTPException(404, "Report not found")
    return _item(*row, detail=True)
