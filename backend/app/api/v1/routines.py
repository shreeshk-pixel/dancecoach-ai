"""L1-L3 reference library (public read) and admin upload / delete (L4, L6)."""

from __future__ import annotations

import logging
import re
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from dancecoach.errors import PipelineError
from dancecoach.preprocess import preprocess
from dancecoach.validation import ALLOWED_CONTAINERS, check_duration, probe, sniff_container, validate_light_and_person

from ...context import AppContext
from ...core.errors import AppError
from ...db.models import AnalysisSession, ReferenceRoutine, User
from ...schemas import DifficultyEnum, RoutineList, RoutineOut
from ...services.seed_service import add_routine_from_pose
from .deps import get_ctx, get_db, require_admin

log = logging.getLogger(__name__)
router = APIRouter(tags=["routines"])
SOURCES = ("self_recorded", "licensed", "aist_plus_plus", "finedance", "other")


def to_out(r: ReferenceRoutine) -> RoutineOut:
    out = RoutineOut.model_validate(r)
    out.preview_url = f"/api/v1/routines/{r.id}/preview" if r.has_video else None
    return out


@router.get("/routines", response_model=RoutineList)
def list_routines(style: str | None = None, difficulty: str | None = None, q: str | None = None,
                  page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                  db: Session = Depends(get_db)) -> RoutineList:
    stmt = select(ReferenceRoutine).where(ReferenceRoutine.is_active == 1, ReferenceRoutine.ingest_status == "ready")
    if style:
        stmt = stmt.where(ReferenceRoutine.style == style)
    if difficulty:
        stmt = stmt.where(ReferenceRoutine.difficulty == difficulty)
    if q:
        stmt = stmt.where(ReferenceRoutine.title.ilike(f"%{q}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(ReferenceRoutine.id).offset((page - 1) * page_size).limit(page_size)).all()
    return RoutineList(items=[to_out(r) for r in rows], page=page, page_size=page_size, total=total or 0)


@router.get("/routines/{routine_id}", response_model=RoutineOut)
def get_routine(routine_id: int, db: Session = Depends(get_db)) -> RoutineOut:
    r = db.get(ReferenceRoutine, routine_id)
    if r is None or not r.is_active or r.ingest_status != "ready":
        raise AppError("NOT_FOUND")
    return to_out(r)


@router.get("/routines/{routine_id}/preview")
def preview(routine_id: int, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db)) -> FileResponse:
    r = db.get(ReferenceRoutine, routine_id)
    vids = sorted(ctx.storage.reference_dir(routine_id).glob("video.*")) if r is not None else []
    if r is None or not r.has_video or not vids:
        raise AppError("MEDIA_NOT_AVAILABLE")
    return FileResponse(vids[0], media_type="video/mp4")


def slugify(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:56]
    return s or "routine"


def _unique_slug(db: Session, base: str) -> str:
    slug, n = base, 2
    while db.scalars(select(ReferenceRoutine.id).where(ReferenceRoutine.slug == slug)).first():
        slug, n = f"{base}-{n}", n + 1
    return slug


def _bad(field: str, issue: str) -> AppError:
    return AppError("VALIDATION_ERROR", {"fields": [{"field": field, "issue": issue}]})


@router.post("/routines", status_code=status.HTTP_201_CREATED, response_model=RoutineOut)
async def create_routine(video: UploadFile = File(...), title: str = Form(..., min_length=1, max_length=120),
                         style: str = Form(..., min_length=1, max_length=40), difficulty: DifficultyEnum = Form(...),
                         bpm: float | None = Form(None), description: str | None = Form(None, max_length=1000),
                         source: str = Form("self_recorded"), attribution: str | None = Form(None),
                         ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db),
                         admin: User | None = Depends(require_admin)) -> RoutineOut:
    """Admin upload: validate video -> extract pose locally -> check it preprocesses -> store pose.json + row.

    The raw video is deleted after extraction unless RETAIN_REFERENCE_VIDEO=true (then kept for previews).
    Runs synchronously (one admin action at a time); returns 201 with the ready routine.
    """
    s = ctx.settings
    if bpm is not None and not (40 <= bpm <= 240):
        raise _bad("bpm", "must be between 40 and 240")
    if source not in SOURCES:
        raise _bad("source", f"must be one of {list(SOURCES)}")
    if source in ("aist_plus_plus", "finedance") and not (attribution or "").strip():
        raise _bad("attribution", "required for dataset-derived routines (licence)")
    ext = Path(video.filename or "").suffix.lower()
    if ext not in s.allowed_video_extensions:
        raise AppError("UNSUPPORTED_FORMAT", {"received_extension": ext, "allowed": s.allowed_video_extensions})
    work = f"ref-{uuid.uuid4()}"
    sid = str(uuid.uuid4())  # temp folder id (re-uses the upload size guard)
    path, _size = await ctx.storage.save_upload(sid, video, ext, s.max_upload_mb * 1024 * 1024)
    try:
        if sniff_container(path) not in ALLOWED_CONTAINERS:
            raise AppError("UNSUPPORTED_FORMAT", {"received_extension": ext, "allowed": s.allowed_video_extensions})
        try:
            pr = await run_in_threadpool(probe, path)
            check_duration(pr, s.min_duration_s, s.max_reference_duration_s)
        except PipelineError as exc:
            raise AppError(exc.code, exc.details) from exc

        def _extract():
            ex = ctx.extractor_factory()
            try:
                validate_light_and_person(path, ex.detect_people, s.validation_sample_frames, s.min_detect_ratio,
                                          s.low_light_fail_luma, s.low_light_warn_luma)
                seq = ex.extract(path, None)
            finally:
                close = getattr(ex, "close", None)
                if close:
                    close()
            if seq.detected_ratio < s.min_detect_ratio:
                raise PipelineError("NO_PERSON_DETECTED", {"detected_ratio": round(seq.detected_ratio, 3)})
            try:
                preprocess(seq, ctx.pipeline_settings().preprocess)  # proves the pose is usable
            except ValueError as exc:
                raise PipelineError("NO_PERSON_DETECTED", {"reason": str(exc)[:200]}) from exc
            beats = None
            if bpm is None:
                from dancecoach.audio import load_beats

                beats, _ = load_beats(None, path, s.ffmpeg_path)
            return seq, beats

        try:
            seq, beats = await run_in_threadpool(_extract)
        except PipelineError as exc:
            raise AppError(exc.code, exc.details) from exc
        est_bpm = bpm if bpm is not None else (round(beats.bpm, 1) if beats and beats.bpm and 40 <= beats.bpm <= 240 else None)
        r = add_routine_from_pose(db, ctx.storage, seq, slug=_unique_slug(db, slugify(title)), title=title.strip(),
                                  style=style.strip().lower(), bpm=est_bpm, difficulty=difficulty.value, source=source,
                                  attribution=(attribution or "").strip() or None, has_video=s.retain_reference_video,
                                  description=(description or "").strip() or None,
                                  created_by=admin.id if admin else None, has_audio=beats is not None)
        if s.retain_reference_video:
            shutil.copy2(path, ctx.storage.reference_dir(r.id) / f"video{ext}")
        log.info("routine_ingested", extra={"routine_id": r.id, "work": work, "frames": seq.frame_count})
        return to_out(r)
    finally:
        ctx.storage.delete_tmp(sid)  # raw upload deleted after extraction (or on any failure)


@router.delete("/routines/{routine_id}")
def delete_routine(routine_id: int, ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db),
                   admin: User | None = Depends(require_admin)) -> dict:
    """Hard-delete (row + pose.json) when unused; deactivate when sessions reference it (FK RESTRICT)."""
    r = db.get(ReferenceRoutine, routine_id)
    if r is None:
        raise AppError("NOT_FOUND")
    used = db.scalar(select(func.count()).select_from(AnalysisSession).where(AnalysisSession.routine_id == routine_id))
    if used:
        r.is_active = 0
        db.commit()
        return {"action": "deactivated", "routine_id": routine_id, "sessions_referencing": used}
    db.delete(r)
    db.commit()
    shutil.rmtree(ctx.storage.reference_dir(routine_id), ignore_errors=True)
    return {"action": "deleted", "routine_id": routine_id}
