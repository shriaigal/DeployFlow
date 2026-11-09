from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.db import get_db
from app.models import GithubConnection, User

router = APIRouter(tags=["settings"])


class NotificationPrefs(BaseModel):
    email_enabled: bool = False  # e-mail delivery is not implemented yet; preference is stored only
    deployment_failure: bool = True
    deployment_success: bool = True
    application_down: bool = True
    high_cpu: bool = True
    high_memory: bool = True
    security_findings: bool = True
    cpu_threshold_percent: int = Field(default=85, ge=1, le=100)
    memory_threshold_percent: int = Field(default=85, ge=1, le=100)


@router.get("/settings/notifications", response_model=NotificationPrefs)
def get_prefs(user: User = Depends(get_current_user)):
    return NotificationPrefs(**(user.notification_prefs or {}))


@router.put("/settings/notifications", response_model=NotificationPrefs)
def put_prefs(body: NotificationPrefs, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.notification_prefs = body.model_dump()
    db.commit()
    return body


@router.get("/github/status")
def github_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = get_settings()
    conns = db.scalars(select(GithubConnection).where(GithubConnection.user_id == user.id)).all()
    return {"github_app_configured": bool(s.github_app_id and s.github_private_key),
            "webhook_secret_configured": bool(s.github_webhook_secret),
            "install_flow_implemented": False,
            "connections": [{"id": c.id, "account_login": c.account_login, "status": c.status} for c in conns]}
