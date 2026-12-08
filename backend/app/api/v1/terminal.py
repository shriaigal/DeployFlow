import asyncio
import json
import uuid
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
import jwt

from app.api.deps import get_current_user, get_owned_project
from app.core.config import get_settings
from app.core.db import SessionLocal, get_db
from app.models import DeploymentEnvironment, Project, User
from app.services.crypto import decrypt_json
from app.services.terminal_service import terminal_manager
from app.services.workspace_service import get_workspace_dir

router = APIRouter(prefix="/terminal", tags=["terminal"])


class CreateSessionIn(BaseModel):
    project_id: uuid.UUID


class ResizeSessionIn(BaseModel):
    cols: int = Field(80, ge=10, le=400)
    rows: int = Field(24, ge=5, le=200)


def _get_project_env_vars(db: Session, project: Project) -> dict[str, str]:
    """Retrieve decrypted environment variables for the project's active environment."""
    row = db.query(DeploymentEnvironment).filter(
        DeploymentEnvironment.project_id == project.id,
        DeploymentEnvironment.name == project.environment,
    ).first()
    if not row or not row.env_vars_encrypted:
        return {}
    try:
        raw = decrypt_json(row.env_vars_encrypted)
        result = {}
        for k, v in raw.items():
            if isinstance(v, dict):
                if v.get("enabled", True):
                    result[k] = str(v.get("value", ""))
            else:
                result[k] = str(v)
        return result
    except Exception:
        return {}


def _authenticate_ws_token(token: str | None = None, refresh_token: str | None = None) -> User | None:
    """
    Validate JWT access token from WebSocket query param or payload.
    Falls back to checking refresh token in the database and signature verification
    so that active sessions whose access token expired during page navigation are not rejected.
    """
    import logging
    logger = logging.getLogger("deployflow.terminal.auth")

    candidate_tokens = [t for t in (token, refresh_token) if t and t not in ("undefined", "null", "")]

    # 1. Try validating as active JWT access token
    for cand in candidate_tokens:
        clean = cand.strip()
        if clean.startswith("Bearer "):
            clean = clean[7:].strip()
        try:
            from app.core.security import decode_access_token
            payload = decode_access_token(clean)
            user_id = payload.get("sub")
            if user_id:
                with SessionLocal() as db:
                    u = db.query(User).filter(User.id == uuid.UUID(str(user_id))).first()
                    if u and u.is_active:
                        return u
        except Exception:
            pass

    # 1b. Signature check even if expired (verifies token was legitimately signed by this server)
    import jwt
    from app.core.security import _secret
    for cand in candidate_tokens:
        clean = cand.strip()
        if clean.startswith("Bearer "):
            clean = clean[7:].strip()
        try:
            payload = jwt.decode(clean, _secret(), algorithms=["HS256"], options={"verify_exp": False, "require": ["sub"]})
            user_id = payload.get("sub")
            if user_id:
                with SessionLocal() as db:
                    u = db.query(User).filter(User.id == uuid.UUID(str(user_id))).first()
                    if u and u.is_active:
                        logger.info("Authenticated terminal via signature verified token for user %s", user_id)
                        return u
        except Exception:
            pass

    # 2. Fallback: Validate candidate as refresh token against the database
    from datetime import datetime, timezone
    from app.core.security import hash_refresh_token
    from app.models import RefreshToken

    for cand in candidate_tokens:
        clean = cand.strip()
        if clean.startswith("Bearer "):
            clean = clean[7:].strip()
        try:
            h = hash_refresh_token(clean)
            with SessionLocal() as db:
                rt = db.query(RefreshToken).filter(
                    RefreshToken.token_hash == h,
                    RefreshToken.expires_at > datetime.now(timezone.utc),
                ).first()
                if rt:
                    u = db.query(User).filter(User.id == rt.user_id).first()
                    if u and u.is_active:
                        logger.info("Authenticated terminal via refresh token for user %s", u.id)
                        return u
        except Exception:
            pass

    logger.warning("WebSocket terminal authentication failed for provided tokens")
    return None


@router.post("/sessions")
def create_terminal_session(
    body: CreateSessionIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new real terminal session bound to the selected project workspace."""
    project = get_owned_project(db, user, body.project_id)
    ws_dir = get_workspace_dir(db, project.id, user.id)
    env_vars = _get_project_env_vars(db, project)

    session = terminal_manager.create_session(
        user_id=user.id,
        project_id=project.id,
        project_name=project.name,
        workspace_dir=ws_dir,
        env_vars=env_vars,
    )

    return {
        "session_id": session.session_id,
        "project_id": str(project.id),
        "project_name": project.name,
        "workspace": str(ws_dir),
        "created_at": session.created_at.isoformat(),
        "active": session.active,
    }


@router.get("/sessions")
def list_terminal_sessions(
    project_id: uuid.UUID | None = Query(None),
    user: User = Depends(get_current_user),
):
    """List active terminal sessions for the current user."""
    return terminal_manager.list_sessions(user.id, project_id)


@router.get("/sessions/{session_id}")
def get_terminal_session(
    session_id: str,
    user: User = Depends(get_current_user),
):
    """Get status of an active terminal session."""
    session = terminal_manager.get_session(session_id, user.id)
    if not session:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Terminal session not found")
    return {
        "session_id": session.session_id,
        "project_id": str(session.project_id),
        "project_name": session.project_name,
        "workspace": str(session.workspace_dir),
        "active": session.active,
        "created_at": session.created_at.isoformat(),
        "last_activity": session.last_activity.isoformat(),
    }


@router.post("/sessions/{session_id}/resize")
def resize_terminal_session(
    session_id: str,
    body: ResizeSessionIn,
    user: User = Depends(get_current_user),
):
    """Resize the terminal window columns and rows."""
    session = terminal_manager.get_session(session_id, user.id)
    if not session:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Terminal session not found")
    session.resize(body.cols, body.rows)
    return {"status": "ok"}


@router.post("/sessions/{session_id}/stop")
def stop_terminal_process(
    session_id: str,
    user: User = Depends(get_current_user),
):
    """Send SIGINT (Ctrl+C) to stop currently running command in the terminal."""
    session = terminal_manager.get_session(session_id, user.id)
    if not session:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Terminal session not found")
    session.stop_current_process()
    return {"status": "ok", "message": "SIGINT signal sent to process"}


@router.delete("/sessions/{session_id}")
def close_terminal_session(
    session_id: str,
    user: User = Depends(get_current_user),
):
    """Terminate and close a terminal session."""
    closed = terminal_manager.close_session(session_id, user.id)
    if not closed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Terminal session not found")
    return {"status": "ok", "message": "Terminal session closed"}


@router.websocket("/ws/{session_id}")
async def terminal_websocket(
    websocket: WebSocket,
    session_id: str,
    token: str | None = Query(None),
    refresh_token: str | None = Query(None),
):
    """
    WebSocket endpoint for bidirectional streaming with xterm.js terminal.
    Authenticates via JWT token query param or initial auth message.
    """
    await websocket.accept()

    # Authenticate via query parameters
    user = _authenticate_ws_token(token=token, refresh_token=refresh_token)

    if not user:
        # Check if first message is auth payload
        try:
            init_msg = await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
            data = json.loads(init_msg)
            if data.get("type") == "auth":
                user = _authenticate_ws_token(
                    token=data.get("token", ""),
                    refresh_token=data.get("refresh_token", "")
                )
        except Exception:
            pass

    if not user:
        await websocket.send_text("\r\n\x1b[31mAuthentication failed. Disconnecting.\x1b[0m\r\n")
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    session = terminal_manager.get_session(session_id, user.id)
    if not session:
        await websocket.send_text("\r\n\x1b[31mTerminal session not found or expired.\x1b[0m\r\n")
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    # Send recent buffered output to client so history is restored
    if session.output_buffer:
        initial_history = "".join(session.output_buffer)
        await websocket.send_text(initial_history)

    stop_event = asyncio.Event()

    async def pty_reader():
        """Continuously read from PTY and send to WebSocket."""
        try:
            while not stop_event.is_set():
                chunk = session.read_available()
                if chunk:
                    await websocket.send_text(chunk)
                await asyncio.sleep(0.02)
        except Exception:
            pass

    reader_task = asyncio.create_task(pty_reader())

    try:
        while True:
            data = await websocket.receive_text()
            # Check for JSON control message
            if data.startswith("{") and data.endswith("}"):
                try:
                    msg = json.loads(data)
                    msg_type = msg.get("type")
                    if msg_type == "resize":
                        cols = int(msg.get("cols", 80))
                        rows = int(msg.get("rows", 24))
                        session.resize(cols, rows)
                        continue
                    elif msg_type in ("stop", "sigint"):
                        session.stop_current_process()
                        continue
                    elif msg_type == "ping":
                        await websocket.send_text(json.dumps({"type": "pong"}))
                        continue
                    elif msg_type == "auth":
                        continue
                except Exception:
                    pass

            # Regular terminal input keystrokes/commands
            session.write(data)
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        stop_event.set()
        reader_task.cancel()
