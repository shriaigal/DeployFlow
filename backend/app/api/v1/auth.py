from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import (create_access_token, hash_password, hash_refresh_token, new_refresh_token,
                               verify_password)
from app.models import RefreshToken, Role, User
from app.schemas.auth import LoginIn, RefreshIn, RegisterIn, TokenOut, UserOut
from app.services.audit import audit

router = APIRouter(prefix="/auth", tags=["auth"])
_DUMMY_HASH = hash_password("dummy-password-for-timing")


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _user_out(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, full_name=u.full_name, role=u.role.name)


def _issue(db: Session, user: User) -> TokenOut:
    plain, h = new_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=h,
                        expires_at=datetime.now(timezone.utc) + timedelta(days=get_settings().refresh_token_days)))
    return TokenOut(access_token=create_access_token(str(user.id), user.role.name), refresh_token=plain)


@router.post("/register", response_model=UserOut, status_code=201)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    role = db.scalar(select(Role).where(Role.name == "user"))
    if not role:
        role = Role(name="user")
        db.add(role)
        db.flush()
    user = User(email=email, full_name=body.full_name.strip(), password_hash=hash_password(body.password), role_id=role.id)
    db.add(user)
    db.flush()
    audit(db, user.id, "auth.register", "user", user.id, request.client.host if request.client else None)
    db.commit()
    db.refresh(user)
    return _user_out(user)


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    ok = verify_password(user.password_hash if user else _DUMMY_HASH, body.password)
    if not (user and ok and user.is_active):
        audit(db, None, "auth.login_failed", ip=request.client.host if request.client else None)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    tokens = _issue(db, user)
    audit(db, user.id, "auth.login", "user", user.id, request.client.host if request.client else None)
    db.commit()
    return tokens


@router.post("/refresh", response_model=TokenOut)
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(body.refresh_token)))
    if not rt:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")
    if rt.revoked_at is not None:
        # Reuse of a rotated token => assume theft, revoke the whole family for this user.
        db.execute(update(RefreshToken).where(RefreshToken.user_id == rt.user_id, RefreshToken.revoked_at.is_(None))
                   .values(revoked_at=datetime.now(timezone.utc)))
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token has been revoked")
    if _aware(rt.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token expired")
    user = db.get(User, rt.user_id)
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token")
    rt.revoked_at = datetime.now(timezone.utc)
    tokens = _issue(db, user)
    db.commit()
    return tokens


@router.post("/logout", status_code=204)
def logout(body: RefreshIn, db: Session = Depends(get_db)):
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(body.refresh_token)))
    if rt and rt.revoked_at is None:
        rt.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return Response(status_code=204)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return _user_out(user)


# ---------------- profile & password management ----------------
import logging  # noqa: E402

from app.core.security import hash_refresh_token as _h  # noqa: E402,F401
from app.models import PasswordResetToken  # noqa: E402
from app.schemas.auth import ChangePasswordIn, ForgotIn, ProfileUpdate, ResetIn  # noqa: E402

log = logging.getLogger("deployflow.auth")


def _revoke_all(db: Session, user_id):
    db.execute(update(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
               .values(revoked_at=datetime.now(timezone.utc)))


@router.put("/me", response_model=UserOut)
def update_me(body: ProfileUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.full_name = body.full_name.strip()
    db.commit()
    return _user_out(user)


@router.post("/change-password", response_model=TokenOut)
def change_password(body: ChangePasswordIn, request: Request, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not verify_password(user.password_hash, body.current_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    _revoke_all(db, user.id)  # every other session must log in again
    tokens = _issue(db, user)
    audit(db, user.id, "auth.change_password", "user", user.id, request.client.host if request.client else None)
    db.commit()
    return tokens


@router.post("/forgot-password", status_code=202)
def forgot_password(body: ForgotIn, db: Session = Depends(get_db)):
    """Always answers 202 so the endpoint cannot be used to discover registered e-mails."""
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user and user.is_active:
        plain, h = new_refresh_token()
        db.add(PasswordResetToken(user_id=user.id, token_hash=h, expires_at=datetime.now(timezone.utc)
                                  + timedelta(minutes=get_settings().reset_token_minutes)))
        db.commit()
        s = get_settings()
        if s.log_reset_links:  # development only; no e-mail provider is integrated yet
            log.warning("PASSWORD RESET LINK (dev): %s/reset-password?token=%s", s.frontend_url, plain)
    return {"message": "If that e-mail is registered, a reset link has been issued."}


@router.post("/reset-password", status_code=204)
def reset_password(body: ResetIn, db: Session = Depends(get_db)):
    t = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_refresh_token(body.token)))
    if not t or t.used_at is not None or _aware(t.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Reset token is invalid or expired")
    user = db.get(User, t.user_id)
    user.password_hash = hash_password(body.new_password)
    t.used_at = datetime.now(timezone.utc)
    _revoke_all(db, user.id)
    audit(db, user.id, "auth.reset_password", "user", user.id)
    db.commit()
    return Response(status_code=204)
