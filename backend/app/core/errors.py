"""AppError, the single error-code catalogue, and FastAPI exception handlers."""

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)

# code -> (http status, message template, hint)
CATALOGUE: dict[str, tuple[int, str, str]] = {
    "UNSUPPORTED_FORMAT": (415, "This file type isn't supported.", "Upload an MP4, MOV, AVI or WebM video."),
    "FILE_TOO_LARGE": (413, "That file is larger than the {max_mb} MB limit.", "Trim the clip or export at 720p."),
    "VIDEO_TOO_SHORT": (422, "The video is {duration_s} s long; at least {min_s} s is needed.",
                        "Record the whole routine segment, not just a moment."),
    "VIDEO_TOO_LONG": (422, "The video is {duration_s} s long; the maximum is {max_s} s.", "Trim to the part you want analysed."),
    "VIDEO_UNREADABLE": (422, "We couldn't read frames from this video.", "Re-export the video as MP4 (H.264) and try again."),
    "NO_PERSON_DETECTED": (422, "We couldn't find a person in this video.",
                           "Keep your whole body in frame, facing the camera, with nothing blocking the view."),
    "LOW_LIGHT": (422, "The video is too dark for us to track your body.",
                  "Add light in front of you and avoid a bright window behind you."),
    "REFERENCE_DATA_MISSING": (422, "The reference routine's data could not be loaded.",
                               "Choose another routine or ask the admin to re-ingest it."),
    "PIPELINE_ERROR": (500, "Something went wrong while analysing your video.", "Try again. Your upload has been deleted."),
    "SERVER_RESTARTED": (500, "The server restarted during your analysis.", "Please upload again."),
    "VALIDATION_ERROR": (422, "Some fields are invalid.", "Check the highlighted fields."),
    "BAD_REQUEST": (400, "The request couldn't be read.", ""),
    "CONSENT_REQUIRED": (422, "Please confirm you have permission from everyone in the video.", ""),
    "NOT_FOUND": (404, "We couldn't find that.", ""),
    "SESSION_NOT_READY": (409, "This analysis isn't finished yet.", "Poll the status endpoint."),
    "SESSION_FAILED": (409, "This analysis failed.", "See error details."),
    "REFERENCE_NOT_READY": (409, "That routine isn't ready yet.", ""),
    "MEDIA_NOT_AVAILABLE": (404, "That video isn't available for this session.", ""),
    "MEDIA_DELETED": (410, "The original video was deleted, as you chose.", ""),
    "TOO_MANY_ACTIVE_JOBS": (429, "You already have an analysis running.", "Wait for it to finish."),
    "MUSIC_SOURCE_UNAVAILABLE": (422, "You chose your own music but no music file was attached.",
                                 "Attach an MP3, WAV, M4A or OGG file, or choose another music option."),
    "UNAUTHENTICATED": (401, "Please sign in.", "Your session may have expired."),
    "INVALID_CREDENTIALS": (401, "Email or password is incorrect.", ""),
    "FORBIDDEN": (403, "You don't have permission to do that.", ""),
    "GUEST_MODE_DISABLED": (403, "Guest mode is turned off.", "Create an account or sign in."),
    "EMAIL_TAKEN": (409, "An account with that email already exists.", "Sign in instead."),
    "SESSION_BUSY": (409, "An analysis is still running.", "Wait for it to finish."),
    "INTERNAL_ERROR": (500, "Something went wrong on our side.", ""),
    "NOT_READY": (503, "The service is not ready.", "See details.checks."),
}

# Warning messages (not stored in the DB: 3NF, code -> message lives here).
WARNING_MESSAGES: dict[str, str] = {
    "LOW_LIGHT": "The video is dim; tracking may be less accurate.",
    "LOW_DETECTION_RATE": "Your body was not detected in some frames; scores may be less reliable.",
    "MIRRORED_SUSPECTED": "Your movement matches the reference better when mirrored. Try the 'Mirror my video' option.",
    "LENGTH_RATIO_EXTREME": "Your clip length is very different from the reference; timing comparison is approximate.",
    "PARTIAL_BODY": "Your legs were often out of frame; knee and hip scores may be unreliable.",
    "MUSIC_UNREADABLE": "We couldn't read beats from your music file; rhythm used the next available source.",
    "LLM_FALLBACK_USED": "AI rewrite unavailable, showing standard (offline) coaching.",
    "TEMPO_MISMATCH": "Your overall tempo differs from the reference by more than 15%; timing was compared after tempo normalisation.",  # noqa: E501
}


def error_body(code: str, details: dict | None = None, request_id: str | None = None) -> dict:
    """Build the standard ``{"error": {...}}`` envelope from the catalogue."""
    status, msg, hint = CATALOGUE.get(code, CATALOGUE["INTERNAL_ERROR"])
    details = details or {}
    try:
        msg = msg.format(**details)
    except (KeyError, IndexError, ValueError):
        pass
    return {"error": {"code": code, "status": status, "message": msg, "hint": hint, "details": details,
                      "request_id": request_id or f"r-{uuid.uuid4().hex[:8]}"}}


class AppError(Exception):
    """Raise anywhere in the API layer to return a catalogue error."""

    def __init__(self, code: str, details: dict | None = None, headers: dict | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details or {}
        self.headers = headers
        self.status = CATALOGUE.get(code, CATALOGUE["INTERNAL_ERROR"])[0]


def install_handlers(app: FastAPI) -> None:
    """Register handlers so every non-2xx response uses the error envelope."""

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(error_body(exc.code, exc.details), status_code=exc.status, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [{"field": ".".join(str(p) for p in e["loc"][1:]), "issue": e["msg"]} for e in exc.errors()]
        return JSONResponse(error_body("VALIDATION_ERROR", {"fields": fields}), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "NOT_FOUND" if exc.status_code == 404 else "BAD_REQUEST" if exc.status_code < 500 else "INTERNAL_ERROR"
        return JSONResponse(error_body(code), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error")
        return JSONResponse(error_body("INTERNAL_ERROR"), status_code=500)
