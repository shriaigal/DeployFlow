import hashlib
import mimetypes
import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Project, User

IGNORED_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "venv",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    ".next",
    ".nuxt",
}

IGNORED_FILES = {
    ".DS_Store",
    "Thumbs.db",
}

BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".bmp", ".tiff",
    ".zip", ".tar", ".gz", ".7z", ".rar",
    ".exe", ".dll", ".so", ".dylib",
    ".pdf", ".woff", ".woff2", ".ttf", ".eot",
    ".pyc", ".pyo", ".pyd",
    ".sqlite", ".db"
}


def get_workspace_dir(db: Session, project_id: uuid.UUID, user_id: uuid.UUID) -> Path:
    """Resolve and validate the root workspace directory for a user project."""
    project = db.query(Project).filter(Project.id == project_id, Project.user_id == user_id).first()
    if not project:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found or access denied")

    s = get_settings()
    base_storage = Path(s.storage_dir).resolve()

    if project.workspace_path:
        ws_path = Path(project.workspace_path).resolve()
        # If relative or in storage
        if not ws_path.exists():
            # Check if it was saved as container path but we are running elsewhere, or vice versa
            alt_path = base_storage / "source_code" / str(user_id) / str(project.id)
            if alt_path.exists():
                ws_path = alt_path.resolve()
            else:
                ws_path.mkdir(parents=True, exist_ok=True)
    else:
        ws_path = (base_storage / "source_code" / str(user_id) / str(project.id)).resolve()
        ws_path.mkdir(parents=True, exist_ok=True)
        project.workspace_path = str(ws_path)
        db.commit()

    if not ws_path.exists():
        ws_path.mkdir(parents=True, exist_ok=True)

    return ws_path


def safe_resolve_path(workspace_root: Path, rel_path: str) -> Path:
    """
    Safely resolve a relative path within the workspace root.
    Strictly prevents path traversal attacks (e.g. '../', '/etc/passwd', absolute paths).
    """
    raw = (rel_path or "").strip()
    if not raw:
        return workspace_root

    # Block absolute paths
    if raw.startswith("/") or raw.startswith("\\") or (len(raw) > 1 and raw[1] == ":"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Absolute path traversal outside workspace is strictly forbidden.",
        )

    clean = raw.replace("\\", "/")
    resolved = (workspace_root / clean).resolve()

    try:
        resolved.relative_to(workspace_root)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: Path traversal outside workspace boundary is strictly forbidden.",
        )

    return resolved


def is_binary_file(filepath: Path) -> bool:
    """Check if file is binary by extension or by checking initial bytes."""
    if filepath.suffix.lower() in BINARY_EXTENSIONS:
        return True
    try:
        with open(filepath, "rb") as f:
            chunk = f.read(1024)
            if b"\x00" in chunk:
                return True
    except Exception:
        return False
    return False


def get_file_hash(filepath: Path) -> str:
    """Compute sha256 hash of a file for change tracking."""
    hasher = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def build_tree_node(path: Path, workspace_root: Path, max_depth: int = 5, current_depth: int = 0) -> dict[str, Any]:
    """Recursively build a tree node representing a file or directory."""
    rel_path = path.relative_to(workspace_root).as_posix() if path != workspace_root else ""
    is_dir = path.is_dir()
    stat = path.stat()

    node: dict[str, Any] = {
        "name": path.name if rel_path else workspace_root.name,
        "path": rel_path,
        "is_directory": is_dir,
        "size": stat.st_size if not is_dir else 0,
        "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(),
        "extension": path.suffix.lower() if not is_dir else "",
    }

    if is_dir:
        children = []
        if current_depth < max_depth:
            try:
                entries = sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
                for entry in entries:
                    if entry.name in IGNORED_DIRS or entry.name in IGNORED_FILES:
                        continue
                    children.append(build_tree_node(entry, workspace_root, max_depth, current_depth + 1))
            except PermissionError:
                pass
        node["children"] = children

    return node


def read_file_content(workspace_root: Path, rel_path: str) -> dict[str, Any]:
    """Read file content and metadata."""
    target = safe_resolve_path(workspace_root, rel_path)
    if not target.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"File not found: {rel_path}")
    if target.is_dir():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Target path is a directory, not a file")

    stat = target.stat()
    binary = is_binary_file(target)

    if binary:
        return {
            "path": rel_path,
            "name": target.name,
            "is_binary": True,
            "content": None,
            "size": stat.st_size,
            "mtime": stat.st_mtime,
            "hash": get_file_hash(target),
            "mime_type": mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        }

    try:
        with open(target, "r", encoding="utf-8") as f:
            content = f.read()
    except UnicodeDecodeError:
        with open(target, "r", encoding="latin-1") as f:
            content = f.read()

    return {
        "path": rel_path,
        "name": target.name,
        "is_binary": False,
        "content": content,
        "size": stat.st_size,
        "mtime": stat.st_mtime,
        "hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "mime_type": mimetypes.guess_type(target.name)[0] or "text/plain"
    }


def write_file_content(
    workspace_root: Path,
    rel_path: str,
    content: str,
    last_known_mtime: float | None = None,
    force: bool = False
) -> dict[str, Any]:
    """
    Safely write content to a file.
    Detects external modification if last_known_mtime is provided and differs from current disk mtime.
    Uses atomic write via temporary file.
    """
    target = safe_resolve_path(workspace_root, rel_path)
    if target.exists() and target.is_dir():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Target is an existing directory")

    target.parent.mkdir(parents=True, exist_ok=True)

    # Detect external conflict
    if target.exists() and last_known_mtime is not None and not force:
        current_mtime = target.stat().st_mtime
        # Allow 0.05s tolerance for filesystem time resolution
        if current_mtime - last_known_mtime > 0.05:
            # File was modified externally!
            try:
                with open(target, "r", encoding="utf-8", errors="ignore") as f:
                    disk_content = f.read()
            except Exception:
                disk_content = ""
            return {
                "conflict": True,
                "message": "File was modified externally by another process or editor.",
                "disk_mtime": current_mtime,
                "disk_content": disk_content,
            }

    # Write atomically
    temp_target = target.with_suffix(f".tmp_{uuid.uuid4().hex[:8]}")
    try:
        with open(temp_target, "w", encoding="utf-8") as f:
            f.write(content)
        # Atomic replace
        temp_target.replace(target)
    finally:
        if temp_target.exists():
            temp_target.unlink(missing_ok=True)

    stat = target.stat()
    return {
        "conflict": False,
        "success": True,
        "path": rel_path,
        "mtime": stat.st_mtime,
        "size": stat.st_size,
        "hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
    }


def create_file_item(workspace_root: Path, rel_path: str, content: str = "") -> dict[str, Any]:
    """Create a new file in the workspace."""
    target = safe_resolve_path(workspace_root, rel_path)
    if target.exists():
        raise HTTPException(status.HTTP_409_CONFLICT, "File or folder already exists")

    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        f.write(content)

    stat = target.stat()
    return {
        "success": True,
        "path": rel_path,
        "name": target.name,
        "is_directory": False,
        "size": stat.st_size,
        "mtime": stat.st_mtime,
    }


def create_directory_item(workspace_root: Path, rel_path: str) -> dict[str, Any]:
    """Create a new folder in the workspace."""
    target = safe_resolve_path(workspace_root, rel_path)
    if target.exists():
        raise HTTPException(status.HTTP_409_CONFLICT, "Folder or file already exists")

    target.mkdir(parents=True, exist_ok=True)
    stat = target.stat()
    return {
        "success": True,
        "path": rel_path,
        "name": target.name,
        "is_directory": True,
        "mtime": stat.st_mtime,
    }


def rename_item(workspace_root: Path, old_rel_path: str, new_rel_path: str) -> dict[str, Any]:
    """Rename or move a file/directory within the workspace."""
    old_target = safe_resolve_path(workspace_root, old_rel_path)
    new_target = safe_resolve_path(workspace_root, new_rel_path)

    if not old_target.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Source file or directory not found")
    if old_target == workspace_root:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot rename the workspace root")
    if new_target.exists():
        raise HTTPException(status.HTTP_409_CONFLICT, "Target destination already exists")

    new_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(old_target), str(new_target))

    return {
        "success": True,
        "old_path": old_rel_path,
        "new_path": new_rel_path,
        "name": new_target.name,
        "is_directory": new_target.is_dir()
    }


def delete_item(workspace_root: Path, rel_path: str) -> dict[str, Any]:
    """Delete a file or directory from the workspace. Protects workspace root."""
    target = safe_resolve_path(workspace_root, rel_path)

    if target == workspace_root:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot delete the workspace root")

    if not target.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Target not found")

    is_dir = target.is_dir()
    if is_dir:
        shutil.rmtree(target)
    else:
        target.unlink()

    return {
        "success": True,
        "path": rel_path,
        "is_directory": is_dir
    }


def search_workspace(workspace_root: Path, query: str, search_type: str = "all", max_results: int = 100) -> list[dict[str, Any]]:
    """
    Search workspace for matching filenames or file contents.
    search_type: 'name' | 'content' | 'all'
    """
    if not query or len(query.strip()) < 2:
        return []

    q = query.strip().lower()
    results = []

    for root, dirs, files in os.walk(workspace_root):
        # Exclude ignored dirs in-place
        dirs[:] = [d for d in dirs if d not in IGNORED_DIRS]

        root_path = Path(root)

        for filename in files:
            if filename in IGNORED_FILES:
                continue

            file_path = root_path / filename
            rel_path = file_path.relative_to(workspace_root).as_posix()

            # 1. Match filename
            name_matched = q in filename.lower()
            if search_type in ("name", "all") and name_matched:
                results.append({
                    "type": "file",
                    "path": rel_path,
                    "filename": filename,
                    "line": None,
                    "preview": None,
                })
                if len(results) >= max_results:
                    return results

            # 2. Match content (for text files)
            if search_type in ("content", "all") and not is_binary_file(file_path):
                try:
                    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                        for line_num, line in enumerate(f, start=1):
                            if q in line.lower():
                                results.append({
                                    "type": "content",
                                    "path": rel_path,
                                    "filename": filename,
                                    "line": line_num,
                                    "preview": line.strip()[:180],
                                })
                                if len(results) >= max_results:
                                    return results
                except Exception:
                    continue

    return results
