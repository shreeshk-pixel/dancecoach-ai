"""UT-PROG-01 streak maths; UT-SEC-01 Argon2id hashing and JWT tokens."""

from datetime import date, datetime, timedelta

import jwt
import pytest

from app.core.security import (create_access_token, create_media_token, decode_access_token, decode_media_token,
                               hash_password, verify_password)
from app.services.progress_service import local_day, streaks

D = date(2026, 12, 11)


@pytest.mark.parametrize("days,cur,longest", [
    ([], 0, 0),
    ([D], 1, 1),
    ([D, D, D - timedelta(1), D - timedelta(2)], 3, 3),            # duplicates count once
    ([D - timedelta(1), D - timedelta(2)], 2, 2),                  # no session yet today: streak still alive
    ([D - timedelta(2), D - timedelta(3)], 0, 2),                  # missed yesterday -> broken
    ([D, D - timedelta(2), D - timedelta(3), D - timedelta(4), D - timedelta(5)], 1, 4),
])
def test_streaks(days, cur, longest):
    assert streaks(days, D) == (cur, longest)


def test_local_day_uses_user_timezone():
    t = datetime(2026, 12, 10, 20, 0)  # 20:00 UTC = 01:30 next day in Asia/Kolkata
    assert local_day(t, "UTC") == date(2026, 12, 10) and local_day(t, "Asia/Kolkata") == date(2026, 12, 11)
    assert local_day(t, "Not/AZone") == date(2026, 12, 10)


def test_argon2id_hash_and_verify():
    h = hash_password("correct-horse-battery")
    assert h.startswith("$argon2id$") and "correct-horse" not in h
    assert verify_password("correct-horse-battery", h) and not verify_password("wrong", h)
    assert not verify_password("x", None) and not verify_password("x", "garbage")


def test_jwt_roundtrip_expiry_and_type():
    t = create_access_token(7, "admin", "s" * 40, 5)
    assert decode_access_token(t, "s" * 40)["sub"] == "7"
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(t, "other-secret" * 4)
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(create_access_token(7, "learner", "s" * 40, -1), "s" * 40)
    m = create_media_token("sid-1", 7, "s" * 40, 60)
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(m, "s" * 40)           # media token is not an access token
    assert decode_media_token(m, "sid-1", "s" * 40) == 7 and decode_media_token(m, "sid-2", "s" * 40) is None
