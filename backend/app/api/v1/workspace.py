import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_project
from app.core.db import get_db
from app.models import Project, User
from app.services.workspace_service import (
    build_tree_node,
    create_directory_item,
    create_file_item,
    delete_item,
    get_workspace_dir,
    read_file_content,
    rename_item,
    search_workspace,
    write_file_content,
)

router = APIRouter(prefix="/workspace", tags=["workspace"])


class WriteFileIn(BaseModel):
    path: str = Field(..., min_length=1)
    content: str
    last_known_mtime: float | None = None
    force: bool = False


class CreateFileIn(BaseModel):
    path: str = Field(..., min_length=1)
    content: str = ""


class CreateDirectoryIn(BaseModel):
    path: str = Field(..., min_length=1)


class RenameItemIn(BaseModel):
    old_path: str = Field(..., min_length=1)
    new_path: str = Field(..., min_length=1)


@router.get("/projects")
def list_workspace_projects(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List all available project workspaces for the authenticated user."""
    projects = db.query(Project).filter(Project.user_id == user.id).order_by(Project.name.asc()).all()
    results = []
    for p in projects:
        try:
            ws = get_workspace_dir(db, p.id, user.id)
            exists = ws.exists()
        except Exception:
            ws = None
            exists = False

        results.append({
            "id": str(p.id),
            "name": p.name,
            "environment": p.environment,
            "detected_language": p.detected_language,
            "detected_framework": p.detected_framework,
            "workspace_path": str(ws) if ws else None,
            "has_workspace": exists,
            "status": p.status,
        })
    return results


@router.get("/{project_id}/tree")
def get_project_tree(
    project_id: uuid.UUID,
    max_depth: int = Query(6, ge=1, le=10),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get the file tree of the project workspace."""
    p = get_owned_project(db, user, project_id)
    ws = get_workspace_dir(db, p.id, user.id)
    tree = build_tree_node(ws, ws, max_depth=max_depth)
    return {"project_id": str(p.id), "project_name": p.name, "workspace_root": str(ws), "tree": tree}


@router.get("/{project_id}/file")
def get_file(
    project_id: uuid.UUID,
    path: str = Query(..., min_length=1),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get file content and stats."""
    p = get_owned_project(db, user, project_id)
    ws = get_workspace_dir(db, p.id, user.id)
    return read_file_content(ws, path)


@router.put("/{project_id}/file")
def save_file(
    project_id: uuid.UUID,
    body: WriteFileIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Save file content with external modification conflict detection."""
    p = get_owned_project(db, user, project_id)
    ws = get_workspace_dir(db, p.id, user.id)
    result = write_file_content(
        workspace_root=ws,
        rel_path=body.path,
        content=body.content,
        last_known_mtime=body.last_known_mtime,
        force=body.force
    )
    if result.get("conflict"):
        return result
    return result


@router.post("/{project_id}/file", status_code=status.HTTP_201_CREATED)
def create_file(
    project_id: uuid.UUID,
    body: CreateFileIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new file in the workspace."""
    p = get_owned_project(db, user, project_id)
    ws = get_workspace_dir(db, p.id, user.id)
    return create_file_item(ws, body.path, body.content)


@router.post("/{project_id}/directory", status_code=status.HTTP_201_CREATED)
def create_directory(
    project_id: uuid.UUID,
    body: CreateDirectoryIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new folder in the workspace."""
    p = get_owned_project(db, user, project_id)
    ws = get_workspace_dir(db, p.id, user.id)
    return create_directory_item(ws, body.path)


@router.post("/{project_id}/rename")
def rename_workspace_item(
    project_id: uuid.UUID,
    body: RenameItemIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Rename or move a file or folder in the workspace."""
    p = get_owned_project(db, user, project_id)
    ws = get_workspace_dir(db, p.id, user.id)
    return rename_item(ws, body.old_path, body.new_path)


@router.delete("/{project_id}/item")
def delete_workspace_item(
    project_id: uuid.UUID,
    path: str = Query(..., min_length=1),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete a file or folder from the workspace."""
    p = get_owned_project(db, user, project_id)
    ws = get_workspace_dir(db, p.id, user.id)
    return delete_item(ws, path)


@router.get("/{project_id}/search")
def search_workspace_items(
    project_id: uuid.UUID,
    q: str = Query(..., min_length=2),
    type: str = Query("all", pattern="^(name|content|all)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Search for filenames or file content within the workspace."""
    p = get_owned_project(db, user, project_id)
    ws = get_workspace_dir(db, p.id, user.id)
    matches = search_workspace(ws, q, type)
    return {"query": q, "total": len(matches), "results": matches}
