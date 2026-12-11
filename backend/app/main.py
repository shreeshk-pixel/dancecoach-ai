"""FastAPI app factory and lifespan (schema, seeding, recovery, worker start/stop)."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from dancecoach.pose_extractor import PoseExtractor, download_model

from .api.v1 import analysis, auth, health, live, meta, progress, routines
from .context import AppContext
from .core.config import Settings, get_settings
from .core.errors import install_handlers
from .core.logging_setup import setup_logging
from .db.base import init_schema, make_engine, make_session_factory
from .db.models import AnalysisSession
from .core.security import load_or_create_secret
from .services.seed_service import ensure_admin, ensure_demo_user, seed_demo_routines
from .services.storage_service import StorageService
from .workers.analysis_worker import process_session
from .workers.job_queue import JobQueue

log = logging.getLogger(__name__)


def recover(ctx: AppContext) -> list[str]:
    """Startup recovery: processing -> failed/SERVER_RESTARTED; queued re-enqueued; orphans removed."""
    requeue: list[str] = []
    with ctx.session_factory() as db:
        for s in db.scalars(select(AnalysisSession).where(AnalysisSession.status.in_(["queued", "processing"]))):
            if s.status == "processing" or ctx.storage.find_upload(s.id) is None:
                s.status, s.error_code, s.error_detail = "failed", "SERVER_RESTARTED", json.dumps({})
                s.finished_at = datetime.now(timezone.utc).replace(tzinfo=None)
                ctx.storage.delete_tmp(s.id)
                s.video_deleted_at = s.finished_at
            else:
                requeue.append(s.id)
        db.commit()
        known = set(requeue)
        for sid in ctx.storage.orphan_tmp_ids():
            if sid not in known:
                ctx.storage.delete_tmp(sid)
    return requeue


def create_app(settings: Settings | None = None, extractor_factory: Callable[[], Any] | None = None) -> FastAPI:
    """Build the app. Tests pass their own settings and a fake extractor factory."""
    settings = settings or get_settings()
    setup_logging(settings.log_level)
    engine = make_engine(settings.db_url)
    storage = StorageService(settings.data_dir)

    def default_factory() -> PoseExtractor:
        return PoseExtractor(settings.pose_model_path, max_fps=settings.max_extract_fps)

    ctx = AppContext(settings, engine, make_session_factory(engine), storage, extractor_factory or default_factory)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_schema(engine)
        if extractor_factory is None and settings.pose_model_auto_download and not settings.pose_model_path.exists():
            try:
                download_model(settings.models_dir, settings.pose_model_variant)
            except Exception:  # noqa: BLE001 - readiness endpoint reports it
                log.exception("pose_model_download_failed")
        with ctx.session_factory() as db:
            ensure_demo_user(db)
            seed_demo_routines(db, storage)
            if settings.demo_admin_email and settings.demo_admin_password:
                ensure_admin(db, settings.demo_admin_email, settings.demo_admin_password)
        requeue = recover(ctx)
        ctx.queue = JobQueue(lambda sid: process_session(ctx, sid))
        if settings.start_worker:
            ctx.queue.start()
            for sid in requeue:
                ctx.queue.submit(sid)
        log.info("startup_complete", extra={"auth_mode": settings.auth_mode, "requeued": len(requeue)})
        yield
        if ctx.queue.alive:
            ctx.queue.stop()
        engine.dispose()

    app = FastAPI(title="DanceCoach AI", version=settings.app_version, lifespan=lifespan)
    ctx.jwt_secret = load_or_create_secret(settings.jwt_secret, settings.data_dir)
    app.state.ctx = ctx
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"],
                       allow_headers=["*"], expose_headers=["Content-Range", "Accept-Ranges"])
    install_handlers(app)
    for r in (health.router, meta.router, auth.router, routines.router, analysis.router, progress.router, live.router):
        app.include_router(r, prefix="/api/v1")
    return app


# Run with: uvicorn app.main:create_app --factory  (no import-time side effects)
