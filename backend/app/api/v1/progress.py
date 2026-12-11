"""P1 GET /progress: history (newest first), trend series, streaks, totals and per-routine summary."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db.models import AnalysisSession, User
from ...services.badges_service import compute_badges
from ...services.progress_service import local_day, streaks
from .deps import current_user, get_db

router = APIRouter(tags=["progress"])
METRICS = ["posture", "synchronization", "body_movement", "rhythm", "balance"]


def _iso(dt) -> str | None:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def build_progress(db: Session, user: User, today=None) -> dict:
    rows = db.scalars(select(AnalysisSession).where(AnalysisSession.user_id == user.id)
                      .order_by(AnalysisSession.created_at.desc(), AnalysisSession.id)).all()
    history, done = [], []
    for s in rows:
        sc = {m.metric: m.score for m in s.metric_scores}
        item = {"session_id": s.id, "created_at": _iso(s.created_at), "finished_at": _iso(s.finished_at),
                "status": s.status, "error_code": s.error_code, "difficulty": s.difficulty,
                "routine": {"id": s.routine.id, "title": s.routine.title, "style": s.routine.style},
                "overall": sc.get("overall"), "metrics": {k: sc.get(k) for k in METRICS},
                "video_retained": bool(s.retain_video and s.video_deleted_at is None),
                "results_url": f"/results/{s.id}" if s.status == "done" else None}
        history.append(item)
        if s.status == "done" and item["overall"] is not None:
            done.append((s, item))
    chron = list(reversed(done))
    trend = [{"session_id": it["session_id"], "at": it["created_at"], "overall": it["overall"], **it["metrics"],
              "difficulty": it["difficulty"], "routine_id": it["routine"]["id"]} for _, it in chron]
    today = today or local_day(datetime.now(timezone.utc).replace(tzinfo=None), user.timezone)
    cur, longest = streaks((local_day(s.created_at, user.timezone) for s, _ in done), today)
    scores = [it["overall"] for _, it in done]
    per: dict[int, dict] = {}
    for _, it in chron:
        r = per.setdefault(it["routine"]["id"], {"routine": it["routine"], "sessions": 0, "best": None, "latest": None,
                                                 "first": it["overall"]})
        r["sessions"] += 1
        r["best"] = it["overall"] if r["best"] is None else max(r["best"], it["overall"])
        r["latest"] = it["overall"]
    per_routine = [{**v, "average": None} for v in per.values()]
    for v in per_routine:
        vals = [it["overall"] for _, it in done if it["routine"]["id"] == v["routine"]["id"]]
        v["average"] = round(sum(vals) / len(vals), 2)
        v["improvement"] = round(v["latest"] - v.pop("first"), 2)
    return {
        "user": {"id": user.id, "display_name": user.display_name, "is_guest": bool(user.is_guest)},
        "summary": {"total_sessions": len(rows), "completed_sessions": len(done),
                    "current_streak_days": cur, "longest_streak_days": longest,
                    "average_score": round(sum(scores) / len(scores), 2) if scores else None,
                    "best_score": max(scores) if scores else None,
                    "latest_score": scores[0] if scores else None,
                    "last_practice_at": done[0][1]["created_at"] if done else None},
        "trend": trend, "history": history, "per_routine": per_routine,
        "note": "Scores from different difficulty modes are not strictly comparable.",
    }


@router.get("/progress")
def progress(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    return build_progress(db, user)


@router.get("/progress/summary")
def progress_summary(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    return build_progress(db, user)["summary"]


def build_badges(db: Session, user: User) -> dict:
    """Earned/locked badges recomputed from the same finished sessions /progress uses."""
    p = build_progress(db, user)
    done = [{"session_id": t["session_id"], "at": t["at"], "overall": t["overall"], "difficulty": t["difficulty"],
             "metrics": {k: t.get(k) for k in METRICS}} for t in p["trend"]]
    rows = {s.id: s for s in db.scalars(select(AnalysisSession).where(AnalysisSession.user_id == user.id)).all()}
    days = [local_day(rows[d["session_id"]].created_at, user.timezone) for d in done]
    out = compute_badges(done, days)
    out["streaks"] = {"current_days": p["summary"]["current_streak_days"], "longest_days": p["summary"]["longest_streak_days"]}
    return out


@router.get("/progress/badges")
def progress_badges(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    return build_badges(db, user)
