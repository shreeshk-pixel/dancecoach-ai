"""WS /api/v1/live: real-time live coaching over a WebSocket (Phase 3D).

Query: ``routine_id`` (required), ``difficulty`` (beginner | intermediate | pro, default intermediate),
``mirror`` (bool), ``token`` (JWT; browsers cannot set headers on WebSockets).

Client -> server (JSON text messages, one at a time; wait for the reply before sending the next frame):
  {"type": "landmarks", "landmarks": [[x, y, z, visibility] x 33], "width": 640, "height": 480, "t_ms": 1234}
  {"type": "frame", "image": "<base64 JPEG or data: URL>", "t_ms": 1234}   # decoded in memory, pose-extracted
                                                                            # locally, then discarded (never saved)
  {"type": "reset"} | {"type": "ping"}
Server -> client:
  {"type": "ready", ...} once, then per frame
  {"type": "score", "frame_idx", "live_posture_score" (0..100 or null), "smoothed_score", "worst_joint",
   "error_deg", "signed_error_deg", "cue", "ref_frame_idx", "joint_errors_deg", ...}
  {"type": "error", "code", "message"}  (bad frame: connection stays open; bad routine / auth: then closed 1008)
"""

from __future__ import annotations

import base64
import binascii
import json
import logging

import jwt
import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from dancecoach.config import Difficulty
from dancecoach.live import LiveScorer, parse_landmarks
from dancecoach.pose_types import PoseSequence

from ...core.security import decode_access_token
from ...db.models import ReferenceRoutine, User

router = APIRouter(tags=["live"])
log = logging.getLogger(__name__)
MAX_MESSAGE_CHARS = 2_000_000   # ~1.5 MB JPEG after base64; landmark messages are ~3 kB
MAX_IMAGE_SIDE = 1280


async def _fail(ws: WebSocket, code: str, message: str) -> None:
    await ws.send_json({"type": "error", "code": code, "message": message})
    await ws.close(code=1008)


def _decode_jpeg(data: str) -> np.ndarray:
    import cv2

    if data.startswith("data:"):
        data = data.split(",", 1)[-1]
    buf = np.frombuffer(base64.b64decode(data, validate=True), dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    del buf
    if img is None:
        raise ValueError("not a decodable JPEG/PNG image")
    h, w = img.shape[:2]
    s = MAX_IMAGE_SIDE / max(h, w)
    if s < 1:
        img = cv2.resize(img, (int(w * s), int(h * s)))
    return img


@router.websocket("/live")
async def live(ws: WebSocket) -> None:
    ctx = ws.app.state.ctx
    q = ws.query_params
    await ws.accept()
    tok = q.get("token")
    with ctx.session_factory() as db:
        if ctx.settings.auth_active and tok:
            try:
                claims = decode_access_token(tok, ctx.jwt_secret)
                if db.get(User, int(claims["sub"])) is None:
                    raise ValueError("user_not_found")
            except (jwt.PyJWTError, ValueError, KeyError):
                return await _fail(ws, "UNAUTHENTICATED", "Your sign-in has expired. Please sign in again.")
        elif ctx.settings.auth_required:
            return await _fail(ws, "UNAUTHENTICATED", "Please sign in to use Live Coach.")
        try:
            rid = int(q.get("routine_id", ""))
            diff = Difficulty(q.get("difficulty", "intermediate"))
        except ValueError:
            return await _fail(ws, "VALIDATION_ERROR", "routine_id must be an integer and difficulty one of "
                                                     "beginner, intermediate, pro.")
        r = db.get(ReferenceRoutine, rid)
        if r is None or not r.is_active or r.ingest_status != "ready":
            return await _fail(ws, "ROUTINE_NOT_FOUND", "That routine is not available.")
        title = r.title
    try:
        ref = PoseSequence.load_json(ctx.storage.reference_pose(rid))
        scorer = LiveScorer(ref, diff, mirror=q.get("mirror", "false").lower() in ("1", "true", "yes"))
    except (OSError, ValueError, KeyError):
        return await _fail(ws, "REFERENCE_DATA_MISSING", "The reference pose data for this routine is missing.")
    await ws.send_json({"type": "ready", "routine": {"id": rid, "title": title, "ref_frames": scorer.ref_frames,
                        "ref_fps": scorer.ref_fps, "duration_s": round(scorer.ref_frames / scorer.ref_fps, 2)},
                        "difficulty": diff.value, "band_deg": {"yellow": scorer.band.yellow, "red": scorer.band.red},
                        "privacy": "Frames are processed in memory on this computer and never saved."})
    extractor = None
    try:
        while True:
            text = await ws.receive_text()
            if len(text) > MAX_MESSAGE_CHARS:
                await ws.send_json({"type": "error", "code": "FILE_TOO_LARGE", "message": "Frame message too large."})
                continue
            try:
                msg = json.loads(text)
                kind = msg.get("type") if isinstance(msg, dict) else None
            except ValueError:
                msg, kind = {}, None
            if kind == "ping":
                await ws.send_json({"type": "pong"})
                continue
            if kind == "reset":
                scorer.reset()
                await ws.send_json({"type": "reset_ok"})
                continue
            try:
                t_ms = msg.get("t_ms")
                t_ms = float(t_ms) if t_ms is not None else None
                if kind == "landmarks":
                    lm = parse_landmarks(msg.get("landmarks"))
                    w, h = int(msg.get("width", 640)), int(msg.get("height", 480))
                elif kind == "frame":
                    img = _decode_jpeg(str(msg.get("image", "")))
                    h, w = img.shape[:2]
                    if extractor is None:
                        extractor = ctx.extractor_factory()
                    if not hasattr(extractor, "_make"):
                        del img
                        await ws.send_json({"type": "error", "code": "LIVE_IMAGE_UNSUPPORTED",
                                            "message": "Image frames need the local MediaPipe model; send landmarks."})
                        continue
                    from dancecoach.pose_extractor import landmarks_from_image

                    lm = await run_in_threadpool(landmarks_from_image, extractor, img)
                    del img                                    # frame discarded immediately
                    lm = np.where(np.isfinite(lm), lm, 0.0)    # undetected -> visibility 0
                else:
                    raise ValueError("type must be landmarks, frame, reset or ping")
            except (ValueError, TypeError, binascii.Error) as exc:
                await ws.send_json({"type": "error", "code": "VALIDATION_ERROR", "message": str(exc)[:200]})
                continue
            await ws.send_json(scorer.score(lm, t_ms, w, h))
    except WebSocketDisconnect:
        pass
    finally:
        close = getattr(extractor, "close", None)
        if close:
            close()
