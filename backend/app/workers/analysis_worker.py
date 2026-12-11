"""Runs the pipeline for one session, persists results, and ALWAYS cleans up the upload."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from dancecoach.config import Difficulty
from dancecoach.errors import PipelineError
from dancecoach.pipeline import run_analysis
from dancecoach.pose_types import PoseSequence

from ..context import AppContext
from ..db.models import AnalysisSession, Feedback, JointStat, MetricScore, SessionWarning

log = logging.getLogger(__name__)
ASYNC_CODES = {"NO_PERSON_DETECTED", "LOW_LIGHT", "VIDEO_UNREADABLE", "REFERENCE_DATA_MISSING", "PIPELINE_ERROR"}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def process_session(ctx: AppContext, session_id: str) -> None:
    """Worker entry point for one queued session."""
    db = ctx.session_factory()
    try:
        s = db.get(AnalysisSession, session_id)
        if s is None or s.status != "queued":
            return
        s.status, s.stage, s.progress_pct, s.started_at = "processing", "validating", 1, _now()
        db.commit()
        last = {"pct": 1}

        def progress(stage: str, pct: int) -> None:
            pct = max(last["pct"], min(99, int(pct)))  # non-decreasing
            if pct == last["pct"] and stage == s.stage:
                return
            last["pct"] = pct
            s.stage, s.progress_pct = stage, pct
            db.commit()

        try:
            video = ctx.storage.find_upload(session_id)
            if video is None:
                raise PipelineError("VIDEO_UNREADABLE", {"reason": "upload_missing"}, "validating")
            ref_path = ctx.storage.reference_pose(s.routine_id)
            try:
                ref = PoseSequence.load_json(ref_path)
            except (OSError, ValueError, KeyError) as exc:
                raise PipelineError("REFERENCE_DATA_MISSING", {}, "validating") from exc
            extractor = ctx.extractor_factory()
            weights = ctx.storage.read_weights(session_id)
            try:
                out = run_analysis(video, ref, ctx.storage.results_dir(session_id), Difficulty(s.difficulty),
                                   extractor, ctx.pipeline_settings(weights), bool(s.mirror), progress,
                                   music_path=ctx.storage.find_music(session_id), ref_bpm=s.routine.bpm)
            finally:
                close = getattr(extractor, "close", None)
                if close:
                    close()
            for m in out.metrics:
                db.add(MetricScore(session_id=session_id, metric=m.key, score=m.score, weight=m.weight,
                                   available=int(m.available), reason_code=m.reason_code,
                                   detail_json=json.dumps(m.detail) if m.detail is not None else None))
            db.add(MetricScore(session_id=session_id, metric="overall", score=out.overall, weight=None, available=1))
            for joint, st in out.joint_stats.items():
                db.add(JointStat(session_id=session_id, joint=joint, mean_dev=st["mean_dev"], max_dev=st["max_dev"],
                                 pct_yellow=st["pct_yellow"], pct_red=st["pct_red"]))
            coaching = out.coaching or {"text_source": "template", "summary": "", "summary_template": "",
                                        "issues": out.timeline, "strengths": [], "drills": []}
            coaching, llm_status = _maybe_llm(ctx, s, out, coaching, progress)
            s.llm_status = llm_status
            if llm_status == "failed":
                out.warnings["LLM_FALLBACK_USED"] = {}
            _persist_feedback(db, session_id, coaching)
            ctx.storage.results_dir(session_id).mkdir(parents=True, exist_ok=True)
            (ctx.storage.results_dir(session_id) / "coaching.json").write_text(json.dumps(coaching), encoding="utf-8")
            for code, detail in out.warnings.items():
                db.add(SessionWarning(session_id=session_id, code=code, detail_json=json.dumps(detail)))
            s.video_duration_s = out.video_duration_s
            s.scoring_version = out.scoring_version
            s.status, s.stage, s.progress_pct, s.finished_at = "done", "finished", 100, _now()
            db.commit()
            log.info("session_done", extra={"session_id": session_id, "overall": out.overall,
                                            "timings_s": {k: round(v, 3) for k, v in out.timings_s.items()}})
        except Exception as exc:  # noqa: BLE001 - every failure becomes a stored error code
            db.rollback()
            if isinstance(exc, PipelineError) and exc.code in ASYNC_CODES:
                code, details = exc.code, exc.details
            else:
                log.exception("pipeline_error", extra={"session_id": session_id})
                code, details = "PIPELINE_ERROR", {}
            s = db.get(AnalysisSession, session_id)
            s.status, s.error_code, s.error_detail, s.finished_at = "failed", code, json.dumps(details), _now()
            db.commit()
            log.info("session_failed", extra={"session_id": session_id, "code": code})
    finally:
        _cleanup(ctx, db, session_id)
        db.close()


def _maybe_llm(ctx: AppContext, s: AnalysisSession, out, coaching: dict, progress) -> tuple[dict, str]:
    """Optional numbers-only LLM rewrite; any failure keeps the rule-based coaching."""
    from dancecoach.feedback import build_llm_payload, llm_status_for, rewrite_with_llm

    cfg = ctx.llm_config()
    st = llm_status_for(cfg)
    if st != "pending":
        return coaching, st
    progress("feedback", 99)
    try:
        payload = build_llm_payload(coaching, [{"key": m.key, "score": m.score, "available": m.available} for m in out.metrics],
                                    out.overall, out.joint_stats, s.difficulty, s.routine.style, s.routine.bpm)
    except Exception:  # noqa: BLE001 - never fail a session because of the optional rewrite
        log.exception("llm_payload_error")
        return coaching, "failed"
    new, status, _err = rewrite_with_llm(coaching, payload, cfg, getattr(ctx, "llm_transport", None))
    return new, status


def _persist_feedback(db, session_id: str, coaching: dict) -> None:
    """summary (rank 0), issues (1..N), strengths (N+1..) as feedback rows (Phase 2 rules)."""
    db.add(Feedback(session_id=session_id, rank=0, kind="summary", text_template=(coaching.get("summary_template") or
           coaching.get("summary") or "-")[:600],
                    text_coaching=coaching["summary"][:600] if coaching.get("text_source") == "llm" else None))
    n = 0
    for item in coaching["issues"]:
        n = max(n, item["rank"])
        db.add(Feedback(session_id=session_id, rank=item["rank"], kind="issue", metric=item["metric"],
                        joint=item.get("joint"), start_ms=int(item["start_s"] * 1000), end_ms=int(item["end_s"] * 1000),
                        ref_start_ms=int(item["ref_peak_s"] * 1000), deviation=item["deviation"], unit=item["unit"],
                        severity=item["severity"], text_template=item.get("text_template", item["text"])[:600],
                        text_coaching=(item.get("text_coaching") or None)))
    for k, st in enumerate(coaching.get("strengths", []), start=n + 1):
        db.add(Feedback(session_id=session_id, rank=k, kind="strength", metric=st["metric"], joint=st.get("joint"),
                        deviation=st["deviation"], unit=st["unit"], severity="good",
                        text_template=st.get("text_template", st["text"])[:600], text_coaching=st.get("text_coaching")))


def _cleanup(ctx: AppContext, db, session_id: str) -> None:
    """Guaranteed: delete the upload unless the session is done AND the user opted in."""
    try:
        s = db.get(AnalysisSession, session_id)
        if s is None:
            ctx.storage.delete_tmp(session_id)
            return
        if s.status == "done" and s.retain_video:
            ctx.storage.retain(session_id)
        else:
            if ctx.storage.delete_tmp(session_id) and s.video_deleted_at is None:
                s.video_deleted_at = _now()
                if s.status == "failed":
                    s.retain_video = 0
                db.commit()
    except Exception:
        log.exception("cleanup_error", extra={"session_id": session_id})
        ctx.storage.delete_tmp(session_id)
