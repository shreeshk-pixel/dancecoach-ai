"""Progress maths: practice streaks (calendar days in the user's timezone) and summary statistics."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def local_day(dt_utc_naive: datetime, tz: str) -> date:
    """Convert a naive-UTC DB timestamp to the calendar day in ``tz`` (UTC if unknown)."""
    try:
        z = ZoneInfo(tz or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        z = ZoneInfo("UTC")
    return dt_utc_naive.replace(tzinfo=timezone.utc).astimezone(z).date()


def streaks(days: Iterable[date], today: date) -> tuple[int, int]:
    """Return (current_streak, longest_streak) in days.

    A streak is a run of consecutive calendar days with at least one finished session. The current
    streak counts back from today, or from yesterday if there is no session yet today (the streak is
    still "alive" until the day ends); otherwise it is 0.
    """
    ds = sorted(set(days))
    if not ds:
        return 0, 0
    longest, run = 1, 1
    for a, b in zip(ds, ds[1:]):
        run = run + 1 if (b - a).days == 1 else 1
        longest = max(longest, run)
    s = set(ds)
    anchor = today if today in s else today - timedelta(days=1)
    cur = 0
    while anchor in s:
        cur += 1
        anchor -= timedelta(days=1)
    return cur, longest
