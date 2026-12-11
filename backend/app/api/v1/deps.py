"""Shared FastAPI dependencies: db session, context and the AUTH_MODE-aware current user.

AUTH_MODE:
  off       every request acts as the seeded demo guest; admin routes are open (local single-user dev).
  optional  no token -> demo guest (guest/demo usage); a token must be valid and selects that user;
            admin routes need an admin token.
  on / jwt  every user endpoint needs a valid token.
"""

from __future__ import annotations

from collections.abc import Iterator

import jwt
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from ...context import AppContext
from ...core.errors import AppError
from ...core.security import decode_access_token
from ...db.models import User
from ...services.seed_service import ensure_demo_user


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def get_db(ctx: AppContext = Depends(get_ctx)) -> Iterator[Session]:
    db = ctx.session_factory()
    try:
        yield db
    finally:
        db.close()


def _bearer(request: Request) -> str | None:
    h = request.headers.get("authorization", "")
    if h.lower().startswith("bearer "):
        return h[7:].strip() or None
    return None


def token_user(request: Request, ctx: AppContext, db: Session) -> User | None:
    """User from a valid bearer token, None if no token; raises UNAUTHENTICATED for a bad token."""
    tok = _bearer(request)
    if tok is None:
        return None
    try:
        claims = decode_access_token(tok, ctx.jwt_secret)
    except jwt.PyJWTError as exc:
        raise AppError("UNAUTHENTICATED", {"reason": "invalid_or_expired_token"}) from exc
    u = db.get(User, int(claims["sub"]))
    if u is None:
        raise AppError("UNAUTHENTICATED", {"reason": "user_not_found"})
    return u


def current_user(request: Request, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)) -> User:
    """The acting user according to AUTH_MODE (see module docstring)."""
    if not ctx.settings.auth_active:
        return ensure_demo_user(db)
    u = token_user(request, ctx, db)
    if u is not None:
        return u
    if ctx.settings.auth_required:
        raise AppError("UNAUTHENTICATED", {"reason": "missing_token"})
    return ensure_demo_user(db)


def authenticated_user(request: Request, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)) -> User:
    """A real token is required (profile endpoints), whatever the mode."""
    u = token_user(request, ctx, db)
    if u is None:
        raise AppError("UNAUTHENTICATED", {"reason": "missing_token"})
    return u


def require_admin(request: Request, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)) -> User | None:
    """Admin guard: open when AUTH_MODE=off, otherwise an admin token is required (401 / 403)."""
    if not ctx.settings.auth_active:
        return token_user(request, ctx, db) if _bearer(request) else None
    u = token_user(request, ctx, db)
    if u is None:
        raise AppError("UNAUTHENTICATED", {"reason": "missing_token"})
    if u.role != "admin":
        raise AppError("FORBIDDEN", {"required_role": "admin"})
    return u
