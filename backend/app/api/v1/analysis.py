"""N1 submit, N2 status, N3 results, N5 media (+ /sessions aliases requested in the 3A brief)."""

from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from dancecoach import SCORING_VERSION
from dancecoach.errors import PipelineError
from dancecoach.validation import ALLOWED_CONTAINERS, check_duration, probe, sniff_container

from ...context import AppContext
from ...core.errors import WARNING_MESSAGES, AppError, error_body
from ...db.models import AnalysisSession, ReferenceRoutine, User
from ...schemas import DifficultyEnum, ResultsResponse, StatusResponse, SubmitResponse
from ...core.security import create_media_token, decode_media_token
from .deps import current_user, get_ctx, get_db

log = logging.getLogger(__name__)
router = APIRouter(tags=["analysis"])
STAGES = ["validating", "pose_extraction", "preprocessing", "alignment", "metrics", "rendering"]
LABELS = {"posture": "Posture", "synchronization": "Synchronization", "body_movement": "Body movement",
          "rhythm": "Rhythm", "balance": "Balance"}
DISCLAIMER = ("Scores measure similarity to the chosen reference routine, not artistic quality. "
              "Scores have not been validated against human judgement.")
SEV_WORD = {0: "good", 1: "minor", 2: "major"}


def _iso(dt) -> str | None:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ") if dt else None


def _owned(db: Session, sid: str, user: User) -> AnalysisSession:
    try:
        sid = str(uuid.UUID(sid))
    except ValueError as exc:
        raise AppError("NOT_FOUND") from exc
    s = db.get(AnalysisSession, sid)
    if s is None or s.user_id != user.id:  # 404 (not 403) so ids do not leak existence
        raise AppError("NOT_FOUND")
    return s


def _error_obj(s: AnalysisSession) -> dict | None:
    if s.status != "failed":
        return None
    e = error_body(s.error_code, json.loads(s.error_detail or "{}"))["error"]
    e.pop("request_id", None)
    return e


@router.post("/analysis", status_code=status.HTTP_202_ACCEPTED, response_model=SubmitResponse)
async def submit(video: UploadFile = File(...), routine_id: int = Form(...),
                 difficulty: DifficultyEnum | None = Form(None), retain_video: bool = Form(False),
                 mirror: bool = Form(False), consent_confirmed: bool = Form(False),
                 music: UploadFile | None = File(None), music_source: str | None = Form(None),
                 weights: str | None = Form(None),
                 ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db),
                 user: User = Depends(current_user)) -> SubmitResponse:
    """Validate synchronously (format, size, duration, readability), store temp file, enqueue."""
    s = ctx.settings
    ext = Path(video.filename or "").suffix.lower()  # filename itself is discarded, never logged/stored
    if ext not in s.allowed_video_extensions:
        raise AppError("UNSUPPORTED_FORMAT", {"received_extension": ext, "allowed": s.allowed_video_extensions})
    if not consent_confirmed:
        raise AppError("CONSENT_REQUIRED")
    mext = Path(music.filename or "").suffix.lower() if music is not None and music.filename else None
    if music_source not in (None, "", "upload", "none", "reference"):
        raise AppError("VALIDATION_ERROR", {"fields": [{"field": "music_source", "issue": "must be upload, reference or none"}]})
    if music_source == "upload" and mext is None:
        raise AppError("MUSIC_SOURCE_UNAVAILABLE")
    if mext is not None and mext not in s.allowed_music_extensions:
        raise AppError("UNSUPPORTED_FORMAT", {"field": "music", "received_extension": mext,
                                              "allowed": s.allowed_music_extensions})
    custom_weights = None
    if weights:
        from dancecoach.config import normalise_weights

        try:
            custom_weights = normalise_weights(json.loads(weights))
        except (ValueError, TypeError, AttributeError) as exc:
            raise AppError("VALIDATION_ERROR", {"fields": [{"field": "weights", "issue": str(exc)[:200]}]}) from exc
    routine = db.get(ReferenceRoutine, routine_id)
    if routine is None:
        raise AppError("NOT_FOUND", {"field": "routine_id"})
    if routine.ingest_status != "ready" or not routine.is_active:
        raise AppError("REFERENCE_NOT_READY")
    active = db.scalars(select(AnalysisSession.id).where(AnalysisSession.user_id == user.id,
                                                         AnalysisSession.status.in_(["queued", "processing"]))).first()
    if active:
        raise AppError("TOO_MANY_ACTIVE_JOBS", {"active_session_id": active}, headers={"Retry-After": "5"})

    sid = str(uuid.uuid4())
    path, size = await ctx.storage.save_upload(sid, video, ext, s.max_upload_mb * 1024 * 1024)
    try:
        container = sniff_container(path)
        if container not in ALLOWED_CONTAINERS:
            raise AppError("UNSUPPORTED_FORMAT", {"received_extension": ext, "detected_container": container,
                                                  "allowed": s.allowed_video_extensions})
        try:
            pr = await run_in_threadpool(probe, path)
            check_duration(pr, s.min_duration_s, s.max_duration_s)
        except PipelineError as exc:
            raise AppError(exc.code, exc.details) from exc
        if size <= 0:
            raise AppError("VIDEO_UNREADABLE")
        if mext is not None:
            await ctx.storage.save_music(sid, music, mext, s.max_music_mb * 1024 * 1024)
        if custom_weights:
            ctx.storage.write_weights(sid, custom_weights)
    except BaseException:
        ctx.storage.delete_tmp(sid)  # nothing is stored for synchronous failures
        raise

    row = AnalysisSession(id=sid, user_id=user.id, routine_id=routine.id,
                          difficulty=(difficulty.value if difficulty else user.preferred_difficulty),
                          retain_video=int(retain_video), mirror=int(mirror), scoring_version=SCORING_VERSION,
                          music_source="upload" if mext else "none",
                          video_size_bytes=size, video_duration_s=round(pr.duration_s, 3) or None)
    db.add(row)
    db.commit()
    ctx.queue.submit(sid)
    log.info("session_queued", extra={"session_id": sid, "routine_id": routine.id, "size_bytes": size})
    return SubmitResponse(session_id=sid, status="queued", stage="queued", progress_pct=0,
                          status_url=f"/api/v1/analysis/{sid}/status", poll_after_ms=1000)


@router.get("/analysis/{session_id}/status", response_model=StatusResponse)
def get_status(session_id: str, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db),
               user: User = Depends(current_user)) -> StatusResponse:
    s = _owned(db, session_id, user)
    return StatusResponse(
        session_id=s.id, status=s.status, stage=s.stage, progress_pct=s.progress_pct,
        created_at=_iso(s.created_at), started_at=_iso(s.started_at), finished_at=_iso(s.finished_at),
        stages=STAGES, error=_error_obj(s),
        results_url=f"/api/v1/analysis/{s.id}/results" if s.status == "done" else None,
        poll_after_ms=1000, upload_deleted=ctx.storage.find_upload(s.id) is None)


def build_results(ctx: AppContext, s: AnalysisSession) -> ResultsResponse:
    if s.status in ("queued", "processing"):
        raise AppError("SESSION_NOT_READY", {"status": s.status})
    if s.status == "failed":
        raise AppError("SESSION_FAILED", {"error": _error_obj(s)})
    metrics, overall = [], None
    for m in s.metric_scores:
        if m.metric == "overall":
            overall = m.score
            continue
        metrics.append({"key": m.metric, "label": LABELS[m.metric], "score": m.score, "weight": m.weight,
                        "available": bool(m.available), "reason_code": m.reason_code,
                        "detail": json.loads(m.detail_json) if m.detail_json else None})
    order = list(LABELS)
    metrics.sort(key=lambda m: order.index(m["key"]))
    from dancecoach.config import DIFFICULTY_BANDS, Difficulty

    band = DIFFICULTY_BANDS[Difficulty(s.difficulty)]
    joints = []
    for j in s.joint_stats:
        sev = 0 if j.mean_dev <= band.yellow else 1 if j.mean_dev <= band.red else 2
        joints.append({"joint": j.joint, "mean_dev_deg": j.mean_dev, "max_dev_deg": j.max_dev,
                       "pct_yellow": j.pct_yellow, "pct_red": j.pct_red, "severity": SEV_WORD[sev]})
    retained = ctx.storage.find_retained(s.id) is not None
    rdir = ctx.storage.results_dir(s.id)

    q = ""
    if ctx.settings.auth_active:
        q = "?st=" + create_media_token(s.id, s.user_id, ctx.jwt_secret, ctx.settings.media_token_expires_s)

    def _vid(kind: str) -> dict:
        return ({"available": True, "url": f"/api/v1/analysis/{s.id}/media/{kind}{q}", "content": "skeleton_only"}
                if (rdir / f"{kind}.mp4").exists() else {"available": False, "reason": "NOT_PRODUCED"})

    analysis = _analysis_json(ctx, s.id)
    peaks = {t["rank"]: t for t in analysis.get("timeline", [])}
    timeline = []
    for f in sorted((f for f in s.feedback if f.kind == "issue"), key=lambda f: f.start_ms or 0):
        extra = peaks.get(f.rank, {})
        timeline.append({"id": f.id, "rank": f.rank, "kind": f.kind, "metric": f.metric, "joint": f.joint,
                         "worst_joint": f.joint, "severity": f.severity, "start_ms": f.start_ms, "end_ms": f.end_ms,
                         "start_s": f.start_ms / 1000, "end_s": f.end_ms / 1000,
                         "peak_s": extra.get("peak_s", f.start_ms / 1000), "ref_start_ms": f.ref_start_ms,
                         "deviation": f.deviation, "unit": f.unit, "error_deg": f.deviation if f.unit == "deg" else None,
                         "text": f.text_coaching or f.text_template})
    media = {
        "side_by_side": _vid("side_by_side"),
        "ghost_overlay": _vid("ghost_overlay"),
        "ghost_on_video": {"available": False, "reason": "NOT_RETAINED" if not retained else "PHASE_3C"},
        "original": ({"available": True, "url": f"/api/v1/analysis/{s.id}/media/original{q}", "content": "video"}
                     if retained else {"available": False, "reason": "NOT_RETAINED"}),
    }
    r = s.routine
    return ResultsResponse(
        session={"id": s.id, "status": s.status, "created_at": _iso(s.created_at), "finished_at": _iso(s.finished_at),
                 "difficulty": s.difficulty, "retain_video": bool(s.retain_video), "mirror": bool(s.mirror),
                 "music_source": s.music_source,
                 "scoring_version": s.scoring_version, "llm_status": s.llm_status,
                 "video_duration_s": s.video_duration_s, "video_deleted_at": _iso(s.video_deleted_at),
                 "routine": {"id": r.id, "title": r.title, "style": r.style, "bpm": r.bpm, "difficulty": r.difficulty}},
        scores={"overall": {"score": overall}, "metrics": metrics},
        warnings=[{"code": w.code, "message": WARNING_MESSAGES.get(w.code, w.code),
                   "detail": json.loads(w.detail_json) if w.detail_json else None} for w in s.warnings],
        timeline=timeline, heatmap=joints, joints=joints, coaching=build_coaching(ctx, s, analysis), media=media,
        pdf_url=f"/api/v1/analysis/{s.id}/report.pdf{q}", disclaimer=DISCLAIMER,
        series=analysis.get("series"), beats_s=analysis.get("beats_s", []),
        velocity_peaks_s=analysis.get("velocity_peaks_s", []), alignment=analysis.get("alignment"),
        mistakes=analysis.get("mistakes"), ai_insights=analysis.get("ai_insights"))


def build_coaching(ctx: AppContext, s: AnalysisSession, analysis: dict) -> dict | None:
    """Coaching panel block: summary, strengths, ranked issues, drills, text source (template | llm)."""
    p = ctx.storage.results_dir(s.id) / "coaching.json"
    try:
        c = json.loads(p.read_text(encoding="utf-8")) if p.exists() else analysis.get("coaching")
    except (OSError, ValueError):
        c = analysis.get("coaching")
    if not c:
        return None
    issues = sorted(c.get("issues", []), key=lambda i: i["rank"])
    return {"text_source": c.get("text_source", "template"), "llm_status": s.llm_status,
            "summary": c.get("summary"), "overall_band": c.get("overall_band"),
            "strengths": [{"metric": x["metric"], "joint": x.get("joint"), "text": x["text"]} for x in c.get("strengths", [])],
            "issues": [{"rank": i["rank"], "metric": i["metric"], "joint": i.get("joint"), "joints": i.get("joints", []),
                        "severity": i["severity"], "start_s": i["start_s"], "end_s": i["end_s"], "peak_s": i["peak_s"],
                        "deviation": i["deviation"], "unit": i["unit"], "text": i["text"]} for i in issues],
            "drills": c.get("drills", []),
            "mistakes": (analysis.get("mistakes") or {}).get("items", [])}


@router.get("/analysis/{session_id}/report.pdf")
def get_report(session_id: str, request: Request, st: str | None = None, ctx: AppContext = Depends(get_ctx),
               db: Session = Depends(get_db)) -> Response:
    """N6: privacy-preserving vector PDF (no raster images, never a video frame)."""
    from dancecoach.report_pdf import build_report

    s = _media_session(request, session_id, st, ctx, db)
    res = build_results(ctx, s).model_dump()
    a = _analysis_json(ctx, s.id)
    retained = ctx.storage.find_retained(s.id) is not None
    pdf = build_report(res, a.get("snapshots", []), privacy={"video_deleted_at": res["session"]["video_deleted_at"],
                                                            "retained": retained})
    day = (s.finished_at or s.created_at).strftime("%Y%m%d")
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="dancecoach-report-{day}.pdf"', "Cache-Control": "private, no-store"})


def _media_session(request: Request, session_id: str, st: str | None, ctx: AppContext, db: Session) -> AnalysisSession:
    """Owner check via a signed ?st= media token, else the normal AUTH_MODE user."""
    if st:
        try:
            sid = str(uuid.UUID(session_id))
        except ValueError as exc:
            raise AppError("NOT_FOUND") from exc
        uid = decode_media_token(st, sid, ctx.jwt_secret)
        if uid is None:
            raise AppError("UNAUTHENTICATED", {"reason": "invalid_or_expired_media_token"})
        s = db.get(AnalysisSession, sid)
        if s is None or s.user_id != uid:
            raise AppError("NOT_FOUND")
        return s
    return _owned(db, session_id, current_user(request, ctx, db))


def _analysis_json(ctx: AppContext, sid: str) -> dict:
    p = ctx.storage.results_dir(sid) / "analysis.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


@router.get("/analysis/{session_id}/data")
def get_data(session_id: str, stride: int = 1, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db),
             user: User = Depends(current_user)) -> dict:
    """N4: per-frame arrays behind the timeline (from analysis.json)."""
    s = _owned(db, session_id, user)
    if s.status != "done":
        raise AppError("SESSION_NOT_READY", {"status": s.status})
    a = _analysis_json(ctx, s.id)
    k = max(1, min(int(stride), 100))
    return {"fps": a.get("fps"), "frame_count": a.get("frame_count"), "stride": k, "t_ms": a.get("t_ms", [])[::k],
            "lag_ms": a.get("lag_ms", [])[::k],
            "joint_dev_deg": {j: v[::k] for j, v in a.get("joint_dev_deg", {}).items()},
            "severity": {j: v[::k] for j, v in a.get("severity", {}).items()},
            "beats_ms": [round(x * 1000) for x in a.get("beats_s", [])],
            "velocity_peaks_ms": [round(x * 1000) for x in a.get("velocity_peaks_s", [])]}


@router.get("/analysis/{session_id}/results", response_model=ResultsResponse)
def get_results(session_id: str, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db),
                user: User = Depends(current_user)) -> ResultsResponse:
    return build_results(ctx, _owned(db, session_id, user))


@router.get("/analysis/{session_id}/media/{kind}")
def get_media(session_id: str, kind: str, request: Request, st: str | None = None, ctx: AppContext = Depends(get_ctx),
              db: Session = Depends(get_db)) -> FileResponse:
    """Stream a result video (Starlette FileResponse honours Range -> 206). Auth: header or ?st= token."""
    s = _media_session(request, session_id, st, ctx, db)
    if kind in ("side_by_side", "ghost_overlay"):
        p = ctx.storage.results_dir(s.id) / f"{kind}.mp4"
    elif kind == "original":
        p = ctx.storage.find_retained(s.id)
        if p is None:
            raise AppError("MEDIA_DELETED" if s.video_deleted_at else "MEDIA_NOT_AVAILABLE")
    elif kind == "ghost_on_video":
        raise AppError("MEDIA_NOT_AVAILABLE", {"kind": kind, "reason": "PHASE_3C"})
    else:
        raise AppError("NOT_FOUND")
    if p is None or not p.exists():
        raise AppError("MEDIA_NOT_AVAILABLE", {"kind": kind})
    return FileResponse(p, media_type="video/mp4", headers={"Cache-Control": "private, no-store"})


# ---- Aliases from the Phase 3A brief (/sessions). Same handlers; documented in the 3A report. ----
router.add_api_route("/sessions", submit, methods=["POST"], status_code=202, response_model=SubmitResponse,
                     tags=["aliases"])


@router.get("/sessions/{session_id}", tags=["aliases"])
def get_session_combined(session_id: str, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db),
                         user: User = Depends(current_user)) -> dict:
    """Status plus (when done) the full results block in one call."""
    st = get_status(session_id, ctx, db, user).model_dump()
    s = _owned(db, session_id, user)
    st["results"] = build_results(ctx, s).model_dump() if s.status == "done" else None
    return st


router.add_api_route("/sessions/{session_id}/videos/{kind}", get_media, methods=["GET"], tags=["aliases"])
router.add_api_route("/sessions/{session_id}/report.pdf", get_report, methods=["GET"], tags=["aliases"])
