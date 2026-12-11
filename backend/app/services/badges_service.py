"""Badges & achievements (Phase 3D): computed on demand from the user's real finished sessions.

Nothing is stored: every call recomputes earned/locked badges from ``build_progress`` data (finished
sessions with an overall score, their metric scores and difficulty, and practice days in the user's
timezone), so badges can never disagree with the history. Thresholds are product choices (PLACEHOLDER
until learners are asked what feels motivating), not accuracy claims.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

BADGES_VERSION = "bd-1"


@dataclass(frozen=True)
class BadgeDef:
    key: str
    title: str
    description: str
    icon: str
    kind: str                     # "count" | "streak" | "metric" | "difficulty"
    target: float
    metric: str | None = None     # for kind == "metric"


BADGES: list[BadgeDef] = [
    BadgeDef("first_step", "First Step", "Complete your first analysis session.", "👣", "count", 1),
    BadgeDef("streak_3", "3-Day Streak", "Practise on 3 consecutive days.", "🔥", "streak", 3),
    BadgeDef("streak_7", "7-Day Streak", "Practise on 7 consecutive days.", "🏆", "streak", 7),
    BadgeDef("rhythm_master", "Rhythm Master", "Score 85 or more on Rhythm in one session.", "🎵", "metric", 85, "rhythm"),
    BadgeDef("posture_pro", "Posture Pro", "Score 90 or more on Posture in one session.", "🧍", "metric", 90, "posture"),
    BadgeDef("balanced_dancer", "Balanced Dancer", "Score 85 or more on Balance in one session.", "⚖️", "metric", 85,
             "balance"),
    BadgeDef("all_rounder", "All-Rounder", "Score 85 or more Overall in one session.", "⭐", "metric", 85, "overall"),
    BadgeDef("pro_challenger", "Pro Challenger", "Complete a session in Pro difficulty.", "💎", "difficulty", 1),
]


def _streak_reached(days: list[date], n: int) -> tuple[int, date | None]:
    """(longest run, first day on which a run of length ``n`` was reached)."""
    ds = sorted(set(days))
    if not ds:
        return 0, None
    longest, run, first = 1, 1, ds[0] if n <= 1 else None
    for a, b in zip(ds, ds[1:]):
        run = run + 1 if b - a == timedelta(days=1) else 1
        longest = max(longest, run)
        if first is None and run >= n:
            first = b
    return longest, first


def compute_badges(done: list[dict], practice_days: list[date]) -> dict:
    """Earned + locked badges.

    Args:
        done: finished sessions in chronological order, each ``{"session_id", "at", "overall", "metrics": {...},
            "difficulty"}`` (scores may be None when a metric was unavailable).
        practice_days: local calendar day of each finished session (same order).
    """
    earned, locked = [], []
    for b in BADGES:
        hit: dict | None = None
        best: float = 0.0
        if b.kind == "count":
            best = float(len(done))
            if len(done) >= b.target:
                hit = done[int(b.target) - 1]
        elif b.kind == "metric":
            for s in done:
                v = s["overall"] if b.metric == "overall" else s["metrics"].get(b.metric)
                if v is None:
                    continue
                best = max(best, float(v))
                if hit is None and v >= b.target:
                    hit = s
        elif b.kind == "difficulty":
            pro = [s for s in done if s.get("difficulty") == "pro"]
            best = float(len(pro))
            hit = pro[0] if pro else None
        elif b.kind == "streak":
            longest, day = _streak_reached(practice_days, int(b.target))
            best = float(longest)
            if day is not None:
                idx = next(i for i, d in enumerate(practice_days) if d == day)
                hit = done[idx]
        item = {"key": b.key, "title": b.title, "description": b.description, "icon": b.icon, "kind": b.kind,
                "target": b.target, "metric": b.metric, "progress": round(min(best, b.target), 2),
                "progress_pct": round(100 * min(1.0, best / b.target), 1) if b.target else 100.0}
        if hit is not None:
            earned.append({**item, "earned": True, "earned_at": hit["at"], "session_id": hit["session_id"]})
        else:
            locked.append({**item, "earned": False, "earned_at": None, "session_id": None})
    return {"version": BADGES_VERSION, "earned": earned, "locked": locked,
            "earned_count": len(earned), "total": len(BADGES)}
