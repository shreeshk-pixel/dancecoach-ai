"""Create or promote an admin account (no hard-coded secrets).

Usage (from backend/):
  python scripts/create_admin.py --email you@example.com --name "Shreesh"
The password is read from the DANCECOACH_ADMIN_PASSWORD environment variable, or prompted (hidden).
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings  # noqa: E402
from app.db.base import init_schema, make_engine, make_session_factory  # noqa: E402
from app.services.seed_service import ensure_admin  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--email", required=True)
    ap.add_argument("--name", default="Admin")
    a = ap.parse_args()
    s = get_settings()
    pw = os.environ.get("DANCECOACH_ADMIN_PASSWORD") or getpass.getpass("Admin password (min %d chars): " % s.password_min_len)
    if len(pw) < s.password_min_len:
        sys.exit(f"password must be at least {s.password_min_len} characters")
    engine = make_engine(s.db_url)
    init_schema(engine)
    with make_session_factory(engine)() as db:
        u = ensure_admin(db, a.email, pw, a.name)
        print(f"admin ready: id={u.id} email={u.email}")


if __name__ == "__main__":
    main()
