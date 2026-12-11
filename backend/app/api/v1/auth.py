"""A1-A6 auth endpoints: register, login, guest, me (GET / PATCH / DELETE). Passwords: Argon2id."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...context import AppContext
from ...core.errors import AppError
from ...core.security import create_access_token, hash_password, verify_password
from ...db.models import AnalysisSession, User
from ...schemas import DifficultyEnum
from .deps import authenticated_user, get_ctx, get_db

router = APIRouter(prefix="/auth", tags=["auth"])
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")


class RegisterIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)
    display_name: str = Field(min_length=1, max_length=60)
    timezone: str = Field("UTC", max_length=64)


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class PatchMeIn(BaseModel):
    display_name: str | None = Field(None, min_length=1, max_length=60)
    timezone: str | None = Field(None, max_length=64)
    preferred_difficulty: DifficultyEnum | None = None
    default_retain_video: bool | None = None
    current_password: str | None = None
    new_password: str | None = Field(None, max_length=256)


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "display_name": u.display_name, "role": u.role, "is_guest": bool(u.is_guest),
            "timezone": u.timezone, "preferred_difficulty": u.preferred_difficulty,
            "default_retain_video": bool(u.default_retain_video)}


def token_body(ctx: AppContext, u: User) -> dict:
    s = ctx.settings
    return {"user": user_out(u), "access_token": create_access_token(u.id, u.role, ctx.jwt_secret, s.jwt_expires_min),
            "token_type": "bearer", "expires_in": s.jwt_expires_min * 60}


def _check_tz(tz: str) -> str:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise AppError("VALIDATION_ERROR", {"fields": [{"field": "timezone", "issue": "unknown IANA timezone"}]}) from exc
    return tz


def _check_password(ctx: AppContext, pw: str, field: str = "password") -> None:
    if len(pw) < ctx.settings.password_min_len:
        raise AppError("VALIDATION_ERROR", {"fields": [{"field": field, "issue":
                                                        f"must be at least {ctx.settings.password_min_len} characters"}]})


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)) -> dict:
    """Create a learner account (role is never settable here; admins come from scripts/create_admin.py)."""
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise AppError("VALIDATION_ERROR", {"fields": [{"field": "email", "issue": "not a valid email address"}]})
    _check_password(ctx, body.password)
    if db.scalars(select(User).where(User.email == email)).first():
        raise AppError("EMAIL_TAKEN")
    u = User(email=email, display_name=body.display_name.strip(), password_hash=hash_password(body.password),
             role="learner", is_guest=0, timezone=_check_tz(body.timezone))
    db.add(u)
    db.commit()
    db.refresh(u)
    return token_body(ctx, u)


@router.post("/login")
def login(body: LoginIn, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)) -> dict:
    u = db.scalars(select(User).where(User.email == body.email.strip().lower(), User.is_guest == 0)).first()
    if not verify_password(body.password, u.password_hash if u else None):
        raise AppError("INVALID_CREDENTIALS")
    return token_body(ctx, u)


@router.post("/guest", status_code=status.HTTP_201_CREATED)
def guest(ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)) -> dict:
    """Ephemeral guest account with its own history (demo mode)."""
    if not ctx.settings.guest_mode:
        raise AppError("GUEST_MODE_DISABLED")
    u = User(display_name="Guest", is_guest=1, role="learner")
    db.add(u)
    db.commit()
    db.refresh(u)
    return token_body(ctx, u)


@router.get("/me")
def me(user: User = Depends(authenticated_user)) -> dict:
    return {"user": user_out(user)}


@router.patch("/me")
def patch_me(body: PatchMeIn, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db),
             user: User = Depends(authenticated_user)) -> dict:
    u = db.get(User, user.id)
    if body.display_name is not None:
        u.display_name = body.display_name.strip()
    if body.timezone is not None:
        u.timezone = _check_tz(body.timezone)
    if body.preferred_difficulty is not None:
        u.preferred_difficulty = body.preferred_difficulty.value
    if body.default_retain_video is not None:
        u.default_retain_video = int(body.default_retain_video)
    if body.new_password is not None:
        if u.is_guest:
            raise AppError("FORBIDDEN", {"reason": "guest_password"})
        if not verify_password(body.current_password or "", u.password_hash):
            raise AppError("INVALID_CREDENTIALS")
        _check_password(ctx, body.new_password, "new_password")
        u.password_hash = hash_password(body.new_password)
    db.commit()
    return {"user": user_out(u)}


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(confirm: str = Query(...), ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db),
              user: User = Depends(authenticated_user)) -> Response:
    """Delete files first, then the user row (sessions and children cascade)."""
    if confirm != "DELETE":
        raise AppError("VALIDATION_ERROR", {"fields": [{"field": "confirm", "issue": "must be DELETE"}]})
    sessions = db.scalars(select(AnalysisSession).where(AnalysisSession.user_id == user.id)).all()
    if any(s.status in ("queued", "processing") for s in sessions):
        raise AppError("SESSION_BUSY")
    for s in sessions:
        ctx.storage.delete_session_files(s.id)
    db.delete(db.get(User, user.id))
    db.commit()
    return Response(status_code=204)
