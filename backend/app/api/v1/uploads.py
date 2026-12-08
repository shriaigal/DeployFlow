import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_project
from app.core.config import get_settings
from app.core.db import get_db
from app.models import Project, User
from app.schemas.projects import NAME_RE
from app.services.analyzer import analyze
from app.services.audit import audit
from app.services.zipsafe import UnsafeArchive, safe_extract

router = APIRouter(prefix="/uploads", tags=["uploads"])
ALLOWED_MIME = {"application/zip", "application/x-zip-compressed", "application/octet-stream", "multipart/x-zip"}


def _status_for(analysis: dict) -> str:
    if analysis.get("status") == "unsupported" or analysis.get("confidence") == "low" or analysis.get("template") is None:
        return "needs_configuration"
    return "ready"


@router.post("/zip", status_code=201)
async def upload_zip(request: Request, project_name: str = Form(...), environment: str = Form("dev"), file: UploadFile = File(...),
                     user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = get_settings()
    if not NAME_RE.match(project_name):
        raise HTTPException(422, "Invalid project name (lowercase letters, digits, hyphens)")
    if environment not in ("dev", "prod"):
        raise HTTPException(422, "environment must be dev or prod")
    if not (file.filename or "").lower().endswith(".zip"):
        raise HTTPException(422, "Only .zip files are accepted")
    if file.content_type not in ALLOWED_MIME:
        raise HTTPException(415, f"Unsupported content type: {file.content_type}")

    project = Project(user_id=user.id, name=project_name, source_type="zip", status="uploading", environment=environment)
    db.add(project)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have a project with that name")

    base = Path(s.storage_dir).resolve()
    workspace = base / "source_code" / str(user.id) / str(project.id)
    archive = base / "uploads" / str(user.id) / f"{project.id}.zip"
    archive.parent.mkdir(parents=True, exist_ok=True)
    max_bytes = s.max_upload_mb * 1024 * 1024
    try:
        written = 0
        with open(archive, "wb") as out:
            while chunk := await file.read(64 * 1024):
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(413, f"Upload exceeds {s.max_upload_mb} MB limit")
                out.write(chunk)
        with open(archive, "rb") as fh:
            if fh.read(4) not in (b"PK\x03\x04", b"PK\x05\x06"):
                raise HTTPException(415, "File content is not a ZIP archive")
        try:
            safe_extract(archive, workspace, max_total_bytes=s.max_extracted_mb * 1024 * 1024,
                         max_entries=s.max_zip_entries, max_file_bytes=50 * 1024 * 1024)
        except UnsafeArchive as exc:
            raise HTTPException(422, f"Rejected archive: {exc}")
        analysis = analyze(workspace)
    except HTTPException:
        db.rollback()
        shutil.rmtree(workspace, ignore_errors=True)
        archive.unlink(missing_ok=True)
        raise

    project.workspace_path = str(workspace)
    project.detected_language = analysis.get("language")
    project.detected_framework = analysis.get("framework")
    project.detected_config = analysis
    project.status = _status_for(analysis)
    audit(db, user.id, "upload.zip", "project", project.id, request.client.host if request.client else None,
          {"bytes": written})
    db.commit()
    return {"upload_id": project.id, "project_id": project.id, "status": project.status, "analysis": analysis}


@router.get("/{upload_id}/status")
def upload_status(upload_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """upload_id is the project id created by the upload."""
    p = get_owned_project(db, user, upload_id)
    return {"upload_id": p.id, "status": p.status, "analysis": p.detected_config}
