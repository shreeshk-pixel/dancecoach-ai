"""H1/H2 health endpoints."""

from __future__ import annotations

import shutil

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from dancecoach.visualize.renderer import find_ffmpeg

from ...context import AppContext
from ...core.errors import error_body
from ...db.base import sqlite_version
from .deps import get_ctx

router = APIRouter(tags=["health"])


@router.get("/health")
def health(ctx: AppContext = Depends(get_ctx)) -> dict:
    return {"status": "ok", "version": ctx.settings.app_version}


@router.get("/health/ready")
def ready(ctx: AppContext = Depends(get_ctx)):
    checks: dict = {}
    try:
        checks["database"] = "ok"
        checks["sqlite_version"] = sqlite_version(ctx.engine)
    except Exception:  # noqa: BLE001
        checks["database"] = "error"
    checks["pose_model_file"] = "ok" if ctx.settings.pose_model_path.exists() else "missing"
    checks["ffmpeg"] = "ok" if find_ffmpeg(ctx.settings.ffmpeg_path) else "missing"
    checks["disk_free_mb"] = shutil.disk_usage(ctx.storage.root).free // (1024 * 1024)
    checks["worker"] = "alive" if (ctx.queue is not None and ctx.queue.alive) else "stopped"
    st = ctx.settings
    checks["llm"] = "configured" if st.llm_enabled else ("not_configured" if st.enable_llm_feedback else "disabled")
    ok = checks["database"] == "ok" and checks["pose_model_file"] == "ok" and checks["worker"] == "alive"
    if ok:
        return {"status": "ready", "checks": checks}
    return JSONResponse(error_body("NOT_READY", {"checks": checks}), status_code=503)
