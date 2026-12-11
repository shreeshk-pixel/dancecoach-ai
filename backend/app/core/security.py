"""Password hashing (Argon2id via argon2-cffi) and JWT access / signed media tokens (PyJWT, HS256)."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_ph = PasswordHasher()  # argon2-cffi default type is Argon2id (RFC 9106 low-memory profile)
ALGO = "HS256"


def hash_password(password: str) -> str:
    """Return an encoded Argon2id hash ($argon2id$...)."""
    return _ph.hash(password)


def verify_password(password: str, encoded: str | None) -> bool:
    """Constant-time verify; False on mismatch or a malformed hash."""
    if not encoded:
        _ph.hash("timing-equaliser")  # similar cost when the user doesn't exist
        return False
    try:
        return _ph.verify(encoded, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def load_or_create_secret(configured: str, data_dir: Path) -> str:
    """Use JWT_SECRET if set, else a random 64-byte secret stored in data/db/.jwt_secret (gitignored)."""
    if configured:
        return configured
    p = Path(data_dir) / "db" / ".jwt_secret"
    if p.exists() and p.read_text().strip():
        return p.read_text().strip()
    p.parent.mkdir(parents=True, exist_ok=True)
    s = secrets.token_urlsafe(64)
    p.write_text(s)
    return s


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_access_token(user_id: int, role: str, secret: str, expires_min: int) -> str:
    now = _now()
    return jwt.encode({"sub": str(user_id), "role": role, "typ": "access", "iat": now,
                       "exp": now + timedelta(minutes=expires_min)}, secret, algorithm=ALGO)


def decode_access_token(token: str, secret: str) -> dict:
    """Raise jwt.PyJWTError on any invalid / expired / wrong-type token."""
    claims = jwt.decode(token, secret, algorithms=[ALGO], options={"require": ["exp", "sub"]})
    if claims.get("typ") != "access":
        raise jwt.InvalidTokenError("wrong token type")
    return claims


def create_media_token(session_id: str, user_id: int, secret: str, expires_s: int) -> str:
    """Short-lived token bound to one session (so <video src> and PDF links work without headers)."""
    now = _now()
    return jwt.encode({"sid": session_id, "sub": str(user_id), "typ": "media", "iat": now,
                       "exp": now + timedelta(seconds=expires_s)}, secret, algorithm=ALGO)


def decode_media_token(token: str, session_id: str, secret: str) -> int | None:
    """Return the user id if the media token is valid for ``session_id``, else None."""
    try:
        c = jwt.decode(token, secret, algorithms=[ALGO])
    except jwt.PyJWTError:
        return None
    if c.get("typ") != "media" or c.get("sid") != session_id:
        return None
    return int(c["sub"])
