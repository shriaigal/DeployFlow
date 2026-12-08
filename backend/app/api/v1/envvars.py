import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_project
from app.core.db import get_db
from app.models import DeploymentEnvironment, User
from app.services.audit import audit
from app.services.crypto import decrypt_json, encrypt_json
from app.services.workspace_service import get_workspace_dir

router = APIRouter(prefix="/projects/{project_id}/env", tags=["environment"])
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
MAX_VARS = 100

STANDARD_TEMPLATE_VARS = [
    "DATABASE_URL",
    "REDIS_URL",
    "API_BASE_URL",
    "FRONTEND_URL",
    "BACKEND_URL",
    "JWT_SECRET_KEY",
    "PORT",
    "NODE_ENV"
]


class EnvVarIn(BaseModel):
    name: str
    value: str = Field(max_length=4096)
    enabled: bool = True
    environment: str | None = None


class RevealVarIn(BaseModel):
    name: str
    environment: str | None = None


class ApplyEnvIn(BaseModel):
    environment: str | None = None
    overwrite: bool = True


def _row(db: Session, project, env_name: str | None = None) -> DeploymentEnvironment:
    target_env = env_name or project.environment or "dev"
    row = db.scalar(
        select(DeploymentEnvironment).where(
            DeploymentEnvironment.project_id == project.id,
            DeploymentEnvironment.name == target_env,
        )
    )
    if not row:
        row = DeploymentEnvironment(project_id=project.id, name=target_env)
        db.add(row)
        db.flush()
    return row


def _load(row) -> dict:
    try:
        return decrypt_json(row.env_vars_encrypted)
    except ValueError as exc:
        raise HTTPException(500, str(exc))


def _normalize_var_entry(val: Any) -> dict:
    if isinstance(val, dict):
        return {
            "value": str(val.get("value", "")),
            "enabled": bool(val.get("enabled", True)),
        }
    return {
        "value": str(val),
        "enabled": True,
    }


@router.get("")
def list_env(
    project_id: uuid.UUID,
    environment: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List environment variables with masked values and enabled flags."""
    p = get_owned_project(db, user, project_id)
    target_env = environment or p.environment or "dev"
    row = _row(db, p, target_env)
    data = _load(row)

    variables = []
    for k in sorted(data):
        entry = _normalize_var_entry(data[k])
        variables.append({
            "name": k,
            "masked_value": "••••••••",
            "enabled": entry["enabled"],
        })

    return {
        "environment": target_env,
        "available_environments": ["dev", "testing", "prod"],
        "variables": variables,
    }


@router.post("/reveal")
def reveal_env_var(
    project_id: uuid.UUID,
    body: RevealVarIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Securely reveal a single environment variable value for the project owner."""
    p = get_owned_project(db, user, project_id)
    target_env = body.environment or p.environment or "dev"
    row = _row(db, p, target_env)
    data = _load(row)

    if body.name not in data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variable not found")

    entry = _normalize_var_entry(data[body.name])
    audit(
        db,
        user.id,
        "env.reveal",
        "project",
        p.id,
        request.client.host if request.client else None,
        {"name": body.name, "env": target_env},
    )
    return {"name": body.name, "value": entry["value"], "enabled": entry["enabled"]}


@router.put("", status_code=204)
def set_env(
    project_id: uuid.UUID,
    body: EnvVarIn,
    request: Request,
    environment: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Add or update an environment variable."""
    p = get_owned_project(db, user, project_id)
    if not NAME_RE.match(body.name):
        raise HTTPException(422, "Variable names must match [A-Za-z_][A-Za-z0-9_]* (max 64 chars)")

    target_env = body.environment or environment or p.environment or "dev"
    row = _row(db, p, target_env)
    data = _load(row)

    if body.name not in data and len(data) >= MAX_VARS:
        raise HTTPException(422, f"At most {MAX_VARS} variables per environment")

    data[body.name] = {
        "value": body.value,
        "enabled": body.enabled,
    }
    row.env_vars_encrypted = encrypt_json(data)
    audit(
        db,
        user.id,
        "env.set",
        "project",
        p.id,
        request.client.host if request.client else None,
        {"name": body.name, "env": target_env},
    )
    db.commit()
    return Response(status_code=204)


@router.delete("/{name}", status_code=204)
def delete_env(
    project_id: uuid.UUID,
    name: str,
    request: Request,
    environment: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete an environment variable."""
    p = get_owned_project(db, user, project_id)
    target_env = environment or p.environment or "dev"
    row = _row(db, p, target_env)
    data = _load(row)

    if name not in data:
        raise HTTPException(404, "Variable not found")

    del data[name]
    row.env_vars_encrypted = encrypt_json(data) if data else None
    audit(
        db,
        user.id,
        "env.delete",
        "project",
        p.id,
        request.client.host if request.client else None,
        {"name": name, "env": target_env},
    )
    db.commit()
    return Response(status_code=204)


@router.get("/template")
def get_env_template_comparison(
    project_id: uuid.UUID,
    environment: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Compare configured environment variables against template (.env.example in workspace or standard).
    """
    p = get_owned_project(db, user, project_id)
    target_env = environment or p.environment or "dev"
    row = _row(db, p, target_env)
    configured = _load(row)

    # Detect .env.example or .env.template in project workspace
    template_vars = []
    template_source = "default"
    try:
        ws = get_workspace_dir(db, p.id, user.id)
        example_file = ws / ".env.example"
        if not example_file.exists():
            example_file = ws / ".env.template"

        if example_file.exists():
            template_source = example_file.name
            with open(example_file, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k = line.split("=", 1)[0].strip()
                        if NAME_RE.match(k):
                            template_vars.append(k)
    except Exception:
        pass

    if not template_vars:
        template_vars = STANDARD_TEMPLATE_VARS

    configured_keys = set(configured.keys())
    template_keys = set(template_vars)

    missing = sorted(list(template_keys - configured_keys))
    matched = sorted(list(template_keys & configured_keys))
    extra = sorted(list(configured_keys - template_keys))

    return {
        "environment": target_env,
        "template_source": template_source,
        "required_variables": template_vars,
        "missing_variables": missing,
        "matched_variables": matched,
        "extra_variables": extra,
        "total_required": len(template_vars),
        "total_configured": len(configured_keys),
    }


@router.post("/apply-to-workspace")
def apply_env_to_workspace(
    project_id: uuid.UUID,
    body: ApplyEnvIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Export the active centralized environment variables directly into a .env file in the workspace.
    """
    p = get_owned_project(db, user, project_id)
    target_env = body.environment or p.environment or "dev"
    row = _row(db, p, target_env)
    data = _load(row)

    ws = get_workspace_dir(db, p.id, user.id)
    env_file = ws / ".env"

    if env_file.exists() and not body.overwrite:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A .env file already exists in the project workspace. Set overwrite=true to confirm update."
        )

    lines = [
        f"# DeployFlow Centralized Environment: {target_env.upper()}",
        f"# Generated automatically for project: {p.name}",
        ""
    ]
    for k in sorted(data):
        entry = _normalize_var_entry(data[k])
        if entry["enabled"]:
            val = entry["value"]
            if "\n" in val or " " in val or "#" in val:
                escaped = val.replace('"', '\\"')
                lines.append(f'{k}="{escaped}"')
            else:
                lines.append(f"{k}={val}")

    lines.append("")
    content = "\n".join(lines)

    with open(env_file, "w", encoding="utf-8") as f:
        f.write(content)

    return {
        "success": True,
        "message": f"Successfully applied {len(data)} variables to {env_file.name}",
        "file_path": ".env",
    }


@router.post("/import-from-workspace")
def import_env_from_workspace(
    project_id: uuid.UUID,
    environment: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Parse an existing .env file from the project workspace into centralized environment storage.
    """
    p = get_owned_project(db, user, project_id)
    target_env = environment or p.environment or "dev"
    ws = get_workspace_dir(db, p.id, user.id)
    env_file = ws / ".env"

    if not env_file.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No .env file found in the workspace root")

    imported_count = 0
    row = _row(db, p, target_env)
    data = _load(row)

    with open(env_file, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if NAME_RE.match(k):
                    data[k] = {"value": v, "enabled": True}
                    imported_count += 1

    row.env_vars_encrypted = encrypt_json(data)
    db.commit()

    return {
        "success": True,
        "imported_count": imported_count,
        "total_variables": len(data),
        "environment": target_env,
    }
