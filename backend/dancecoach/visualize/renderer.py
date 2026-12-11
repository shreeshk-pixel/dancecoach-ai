"""Side-by-side skeleton video renderer with browser-friendly H.264 re-encode."""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

from ..skeleton import JOINTS
from .draw import BG, MUTED, PANEL, PINK, TEAL, TEXT, draw_skeleton

log = logging.getLogger(__name__)

PANEL_W, PANEL_H, HEADER = 420, 520, 44


def find_ffmpeg(explicit: str | None = None) -> str | None:
    """Return an ffmpeg executable: explicit setting, then PATH, then the imageio-ffmpeg binary."""
    if explicit and Path(explicit).exists():
        return explicit
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # pragma: no cover - optional dependency
        return None


def _panel(xyz: np.ndarray, valid: np.ndarray, title: str, colour, sev: dict[str, int] | None) -> np.ndarray:
    img = np.full((PANEL_H, PANEL_W, 3), PANEL, np.uint8)
    cv2.putText(img, title, (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.75, TEXT, 2, cv2.LINE_AA)
    draw_skeleton(img, xyz, valid, (PANEL_W // 2, int(PANEL_H * 0.55)), 120.0, colour, sev)
    return img


def render_side_by_side(out_path: Path, user_xyz: np.ndarray, user_valid: np.ndarray, ref_xyz: np.ndarray,
                        ref_valid: np.ndarray, severity: np.ndarray, fps: float,
                        ffmpeg: str | None = None) -> dict:
    """Render learner (left, joints coloured by severity) and reference (right, teal) skeletons.

    Layout follows Phase 2 N5 (learner left, reference right). Output contains only canvas
    and skeleton colours, never camera pixels.

    Returns a dict with frame count, size and the codec actually produced.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n = min(len(user_xyz), len(ref_xyz))
    width, height = PANEL_W * 2 + 24, PANEL_H + HEADER + 16
    raw = out_path.with_name(out_path.stem + ".raw.mp4")
    vw = cv2.VideoWriter(str(raw), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    if not vw.isOpened():
        raise RuntimeError("OpenCV VideoWriter could not open mp4v output")
    try:
        for i in range(n):
            frame = np.full((height, width, 3), BG, np.uint8)
            sev = {name: int(severity[i, j]) for j, name in enumerate(JOINTS[: severity.shape[1]])}
            left = _panel(user_xyz[i], user_valid[i], "You", PINK, sev)
            right = _panel(ref_xyz[i], ref_valid[i], "Reference", TEAL, None)
            frame[HEADER:HEADER + PANEL_H, 8:8 + PANEL_W] = left
            frame[HEADER:HEADER + PANEL_H, 16 + PANEL_W:16 + 2 * PANEL_W] = right
            cv2.putText(frame, f"t = {i / fps:5.1f} s   o on track  ^ check  # fix", (12, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, MUTED, 1, cv2.LINE_AA)
            vw.write(frame)
    finally:
        vw.release()
    codec = _encode_h264(raw, out_path, ffmpeg)
    return {"frames": n, "width": width, "height": height, "fps": fps, "codec": codec}


def _encode_h264(raw: Path, out_path: Path, ffmpeg: str | None) -> str:
    """Re-encode an mp4v file to browser-friendly H.264/yuv420p/faststart; fall back to mpeg4."""
    codec = "mpeg4"
    exe = find_ffmpeg(ffmpeg)
    if exe:
        cmd = [exe, "-y", "-v", "error", "-i", str(raw), "-c:v", "libx264", "-pix_fmt", "yuv420p",
               "-preset", "veryfast", "-crf", "26", "-movflags", "+faststart", "-an", str(out_path)]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if res.returncode == 0:
            raw.unlink(missing_ok=True)
            codec = "h264"
        else:
            log.warning("ffmpeg_failed", extra={"stderr": res.stderr[-300:]})
    if codec != "h264":
        raw.replace(out_path)
        log.warning("h264_unavailable_using_mpeg4", extra={"note": "may not play in all browsers"})
    return codec


GHOST_W, GHOST_H = 560, 600
GHOST_ALPHA = 0.5


def render_ghost_overlay(out_path: Path, user_xyz: np.ndarray, user_valid: np.ndarray, ref_xyz: np.ndarray,
                         ref_valid: np.ndarray, severity: np.ndarray, fps: float,
                         ffmpeg: str | None = None) -> dict:
    """One dark-navy panel: learner skeleton (pink bones, green/yellow/red joints) with the
    DTW-aligned reference drawn on top as a semi-transparent teal ghost. Both are hip-centred, so
    the overlay compares body shape. Skeleton only, never camera pixels; H.264 for browsers.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    n = min(len(user_xyz), len(ref_xyz))
    raw = out_path.with_name(out_path.stem + ".raw.mp4")
    vw = cv2.VideoWriter(str(raw), cv2.VideoWriter_fourcc(*"mp4v"), fps, (GHOST_W, GHOST_H))
    if not vw.isOpened():
        raise RuntimeError("OpenCV VideoWriter could not open mp4v output")
    centre, scale = (GHOST_W // 2, int(GHOST_H * 0.56)), 150.0
    try:
        for i in range(n):
            frame = np.full((GHOST_H, GHOST_W, 3), BG, np.uint8)
            cv2.rectangle(frame, (8, 44), (GHOST_W - 8, GHOST_H - 8), PANEL, -1)
            sev = {name: int(severity[i, j]) for j, name in enumerate(JOINTS[: severity.shape[1]])}
            draw_skeleton(frame, user_xyz[i], user_valid[i], centre, scale, PINK, sev)
            layer = frame.copy()
            draw_skeleton(layer, ref_xyz[i], ref_valid[i], centre, scale, TEAL, None)
            frame = cv2.addWeighted(layer, GHOST_ALPHA, frame, 1 - GHOST_ALPHA, 0)
            cv2.putText(frame, f"t = {i / fps:5.1f} s", (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, MUTED, 1, cv2.LINE_AA)
            cv2.putText(frame, "You", (GHOST_W - 190, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, PINK, 2, cv2.LINE_AA)
            cv2.putText(frame, "Reference ghost", (GHOST_W - 140, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.5, TEAL, 1, cv2.LINE_AA)
            vw.write(frame)
    finally:
        vw.release()
    codec = _encode_h264(raw, out_path, ffmpeg)
    return {"frames": n, "width": GHOST_W, "height": GHOST_H, "fps": fps, "codec": codec}
