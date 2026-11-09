import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_project
from app.core.db import get_db
from app.models import DeploymentEnvironment, User
from app.services.audit import audit
from app.services.crypto import decrypt_json, encrypt_json

router = APIRouter(prefix="/projects/{project_id}/env", tags=["environment"])
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
MAX_VARS = 100


class EnvVarIn(BaseModel):
    name: str
    value: str = Field(max_length=4096)


def _row(db: Session, project) -> DeploymentEnvironment:
    row = db.scalar(select(DeploymentEnvironment).where(DeploymentEnvironment.project_id == project.id,
                                                        DeploymentEnvironment.name == project.environment))
    if not row:
        row = DeploymentEnvironment(project_id=project.id, name=project.environment)
        db.add(row)
        db.flush()
    return row


def _load(row) -> dict:
    try:
        return decrypt_json(row.env_vars_encrypted)
    except ValueError as exc:
        raise HTTPException(500, str(exc))


@router.get("")
def list_env(project_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Values are write-only: the API never returns them, only names and a mask."""
    p = get_owned_project(db, user, project_id)
    data = _load(_row(db, p))
    return {"environment": p.environment, "variables": [{"name": k, "masked_value": "••••••••"} for k in sorted(data)]}


@router.put("", status_code=204)
def set_env(project_id: uuid.UUID, body: EnvVarIn, request: Request, user: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    p = get_owned_project(db, user, project_id)
    if not NAME_RE.match(body.name):
        raise HTTPException(422, "Variable names must match [A-Za-z_][A-Za-z0-9_]* (max 64 chars)")
    row = _row(db, p)
    data = _load(row)
    if body.name not in data and len(data) >= MAX_VARS:
        raise HTTPException(422, f"At most {MAX_VARS} variables per environment")
    data[body.name] = body.value
    row.env_vars_encrypted = encrypt_json(data)
    audit(db, user.id, "env.set", "project", p.id, request.client.host if request.client else None, {"name": body.name})
    db.commit()
    return Response(status_code=204)


@router.delete("/{name}", status_code=204)
def delete_env(project_id: uuid.UUID, name: str, request: Request, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    p = get_owned_project(db, user, project_id)
    row = _row(db, p)
    data = _load(row)
    if name not in data:
        raise HTTPException(404, "Variable not found")
    del data[name]
    row.env_vars_encrypted = encrypt_json(data) if data else None
    audit(db, user.id, "env.delete", "project", p.id, request.client.host if request.client else None, {"name": name})
    db.commit()
    return Response(status_code=204)
