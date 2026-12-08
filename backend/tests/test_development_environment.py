import os
import shutil
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import DeploymentEnvironment, Project, User
from app.services.crypto import decrypt_json, encrypt_json
from app.services.terminal_service import terminal_manager
from app.services.workspace_service import (
    build_tree_node,
    create_directory_item,
    create_file_item,
    delete_item,
    get_workspace_dir,
    read_file_content,
    rename_item,
    safe_resolve_path,
    search_workspace,
    write_file_content,
)


@pytest.fixture
def test_workspace(tmp_path):
    """Creates a temporary isolated project workspace."""
    ws = tmp_path / "test_project"
    ws.mkdir(parents=True, exist_ok=True)

    # Create dummy structure
    (ws / "src").mkdir()
    (ws / "src" / "main.py").write_text("print('hello deployflow')", encoding="utf-8")
    (ws / "package.json").write_text('{"name": "test-app"}', encoding="utf-8")
    (ws / ".env.example").write_text("DATABASE_URL=\nAPI_KEY=\nPORT=8000\n", encoding="utf-8")

    yield ws
    shutil.rmtree(ws, ignore_errors=True)


def test_safe_resolve_path_security(test_workspace):
    """Verify that path traversal attempts are strictly blocked with HTTP 403."""
    # Valid paths inside workspace
    valid_p = safe_resolve_path(test_workspace, "src/main.py")
    assert valid_p == test_workspace / "src" / "main.py"

    root_p = safe_resolve_path(test_workspace, "")
    assert root_p == test_workspace

    # Traversal attempts
    with pytest.raises(HTTPException) as exc_info:
        safe_resolve_path(test_workspace, "../outside.txt")
    assert exc_info.value.status_code == 403

    with pytest.raises(HTTPException) as exc_info:
        safe_resolve_path(test_workspace, "../../etc/passwd")
    assert exc_info.value.status_code == 403

    with pytest.raises(HTTPException) as exc_info:
        safe_resolve_path(test_workspace, "/etc/shadow")
    assert exc_info.value.status_code == 403


def test_workspace_tree_building(test_workspace):
    """Verify tree node generation with files and directories."""
    tree = build_tree_node(test_workspace, test_workspace, max_depth=4)
    assert tree["name"] == "test_project"
    assert tree["is_directory"] is True
    assert len(tree["children"]) >= 3

    names = [c["name"] for c in tree["children"]]
    assert "src" in names
    assert "package.json" in names


def test_file_read_and_atomic_write(test_workspace):
    """Verify reading and atomic file writing."""
    read_res = read_file_content(test_workspace, "src/main.py")
    assert read_res["is_binary"] is False
    assert "hello deployflow" in read_res["content"]

    initial_mtime = read_res["mtime"]

    # Write update
    write_res = write_file_content(
        workspace_root=test_workspace,
        rel_path="src/main.py",
        content="print('updated code')",
        last_known_mtime=initial_mtime,
    )
    assert write_res["success"] is True
    assert write_res["conflict"] is False

    # Verify content updated
    updated_read = read_file_content(test_workspace, "src/main.py")
    assert "updated code" in updated_read["content"]


def test_auto_save_external_conflict_detection(test_workspace):
    """Verify that external disk modifications are detected to prevent overwrite."""
    file_path = test_workspace / "src" / "main.py"
    initial_mtime = file_path.stat().st_mtime

    # Simulate external process (e.g. git checkout or another editor) modifying the file
    import time
    time.sleep(0.1)
    file_path.write_text("modified externally by background process", encoding="utf-8")

    # Try saving with old last_known_mtime
    save_res = write_file_content(
        workspace_root=test_workspace,
        rel_path="src/main.py",
        content="my local editor changes",
        last_known_mtime=initial_mtime,
        force=False,
    )
    assert save_res["conflict"] is True
    assert "modified externally" in save_res["message"]
    assert "modified externally" in save_res["disk_content"]

    # Now force save
    force_res = write_file_content(
        workspace_root=test_workspace,
        rel_path="src/main.py",
        content="my local editor changes",
        last_known_mtime=initial_mtime,
        force=True,
    )
    assert force_res["conflict"] is False
    assert force_res["success"] is True


def test_workspace_file_operations_lifecycle(test_workspace):
    """Verify creating files/folders, renaming, and deleting."""
    # 1. Create file
    new_f = create_file_item(test_workspace, "src/utils.py", "def add(a, b): return a + b")
    assert new_f["success"] is True
    assert (test_workspace / "src" / "utils.py").exists()

    # 2. Create directory
    new_d = create_directory_item(test_workspace, "tests")
    assert new_d["success"] is True
    assert (test_workspace / "tests").is_dir()

    # 3. Rename file
    renamed = rename_item(test_workspace, "src/utils.py", "src/helpers.py")
    assert renamed["success"] is True
    assert not (test_workspace / "src" / "utils.py").exists()
    assert (test_workspace / "src" / "helpers.py").exists()

    # 4. Delete item
    del_res = delete_item(test_workspace, "src/helpers.py")
    assert del_res["success"] is True
    assert not (test_workspace / "src" / "helpers.py").exists()

    # 5. Prevent deleting workspace root
    with pytest.raises(HTTPException) as exc_info:
        delete_item(test_workspace, "")
    assert exc_info.value.status_code == 400


def test_workspace_search(test_workspace):
    """Verify filename and content search."""
    # Search by filename
    name_matches = search_workspace(test_workspace, "package", search_type="name")
    assert len(name_matches) == 1
    assert name_matches[0]["filename"] == "package.json"

    # Search by content
    content_matches = search_workspace(test_workspace, "deployflow", search_type="content")
    assert len(content_matches) >= 1
    assert any("deployflow" in (m["preview"] or "") for m in content_matches)


def test_centralized_envvars_encryption_and_masking():
    """Verify that environment variables are encrypted at rest with Fernet and masked."""
    plain = {"DATABASE_URL": "postgresql://user:secret123@localhost/db", "JWT_SECRET": "topsecret"}
    encrypted = encrypt_json(plain)

    # Check ciphertext does not leak plaintext secrets
    assert "secret123" not in encrypted
    assert "topsecret" not in encrypted

    # Decrypt and verify integrity
    decrypted = decrypt_json(encrypted)
    assert decrypted["DATABASE_URL"] == plain["DATABASE_URL"]
    assert decrypted["JWT_SECRET"] == plain["JWT_SECRET"]


def test_terminal_session_lifecycle(test_workspace):
    """Verify terminal session creation and cleanup."""
    user_id = uuid.uuid4()
    project_id = uuid.uuid4()

    session = terminal_manager.create_session(
        user_id=user_id,
        project_id=project_id,
        project_name="TestProject",
        workspace_dir=test_workspace,
        env_vars={"CUSTOM_VAR": "my_val"},
    )
    assert session.session_id is not None
    assert session.workspace_dir == test_workspace
    assert session.active is True

    # List sessions
    sessions = terminal_manager.list_sessions(user_id)
    assert len(sessions) >= 1
    assert any(s["session_id"] == session.session_id for s in sessions)

    # Stop and close
    session.stop_current_process()
    closed = terminal_manager.close_session(session.session_id, user_id)
    assert closed is True
    assert terminal_manager.get_session(session.session_id, user_id) is None
