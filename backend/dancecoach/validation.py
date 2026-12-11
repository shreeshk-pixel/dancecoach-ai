"""Video validation: container sniffing, probing, brightness and person-presence checks."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .errors import PipelineError

log = logging.getLogger(__name__)

ALLOWED_CONTAINERS = {"mp4", "mov", "avi", "webm"}


def sniff_container(path: Path) -> str | None:
    """Identify the container from magic bytes (content, not extension).

    Returns one of ``mp4``, ``mov``, ``avi``, ``webm``, ``matroska`` or None if unknown.
    """
    with open(path, "rb") as f:
        head = f.read(4096)
    if len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12]
        return "mov" if brand == b"qt  " else "mp4"
    if len(head) >= 12 and head[4:8] in (b"moov", b"mdat", b"wide", b"free"):
        return "mov"
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "avi"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm" if b"webm" in head[:64] else "matroska"
    return None


@dataclass
class ProbeResult:
    """Basic facts about a readable video."""

    fps: float
    frame_count: int
    width: int
    height: int

    @property
    def duration_s(self) -> float:
        """Duration in seconds."""
        return self.frame_count / self.fps if self.fps > 0 else 0.0


def probe(path: Path) -> ProbeResult:
    """Open the video with OpenCV, read one frame, and return fps/frames/size.

    Falls back to counting frames when the container does not report a frame count
    (common for WebM). Raises PipelineError(VIDEO_UNREADABLE) if no frame decodes.
    """
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise PipelineError("VIDEO_UNREADABLE", {"reason": "cannot_open"}, "validating")
        ok, frame = cap.read()
        if not ok or frame is None:
            raise PipelineError("VIDEO_UNREADABLE", {"reason": "no_frames"}, "validating")
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        if not np.isfinite(fps) or fps <= 0 or fps > 240:
            fps = 30.0
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if n <= 0 or n > 10_000_000:
            n = 1
            while cap.grab():
                n += 1
        h, w = frame.shape[:2]
        return ProbeResult(fps=fps, frame_count=n, width=w, height=h)
    finally:
        cap.release()


def check_duration(p: ProbeResult, min_s: float, max_s: float) -> None:
    """Raise VIDEO_TOO_SHORT / VIDEO_TOO_LONG with measured facts."""
    d = round(p.duration_s, 2)
    if d < min_s:
        raise PipelineError("VIDEO_TOO_SHORT", {"duration_s": d, "min_duration_s": min_s, "min_s": min_s}, "validating")
    if d > max_s:
        raise PipelineError("VIDEO_TOO_LONG", {"duration_s": d, "max_duration_s": max_s, "max_s": max_s}, "validating")


def sample_frames(path: Path, n: int) -> list[np.ndarray]:
    """Return up to ``n`` evenly spaced BGR frames (sequential read; robust for all containers)."""
    p = probe(path)
    wanted = set(np.linspace(0, max(0, p.frame_count - 1), num=min(n, p.frame_count)).astype(int).tolist())
    cap = cv2.VideoCapture(str(path))
    frames: list[np.ndarray] = []
    i = 0
    try:
        while len(frames) < len(wanted):
            ok = cap.grab()
            if not ok:
                break
            if i in wanted:
                ok, f = cap.retrieve()
                if ok:
                    frames.append(f)
            i += 1
    finally:
        cap.release()
    return frames


def median_luma(frames: list[np.ndarray]) -> float:
    """Median of per-frame mean luma (0-255, BT.601 via OpenCV grey conversion)."""
    if not frames:
        return 0.0
    return float(np.median([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).mean() for f in frames]))


@dataclass
class LightPersonDecision:
    """Outcome of the brightness + detection decision table."""

    error_code: str | None
    warnings: list[str]
    details: dict


def decide_light_and_person(luma: float, detected_ratio: float, min_ratio: float,
                            fail_luma: float, warn_luma: float, sampled: int = 0, with_person: int = 0) -> LightPersonDecision:
    """Decision table (Phase 2 section 5.7, FR8 vs FR27):

    * dark AND low detection  -> LOW_LIGHT failure
    * low detection (bright)  -> NO_PERSON_DETECTED failure
    * dark but detection OK   -> LOW_LIGHT warning only
    """
    details = {
        "median_brightness": round(luma, 1), "min_brightness": fail_luma,
        "detected_ratio": round(detected_ratio, 3), "min_required_ratio": min_ratio,
        "sampled_frames": sampled, "frames_with_person": with_person,
        "scale": "0-255 luma, PLACEHOLDER thresholds",
    }
    if detected_ratio < min_ratio and luma < fail_luma:
        return LightPersonDecision("LOW_LIGHT", [], details)
    if detected_ratio < min_ratio:
        return LightPersonDecision("NO_PERSON_DETECTED", [], details)
    warns = ["LOW_LIGHT"] if luma < warn_luma else []
    return LightPersonDecision(None, warns, details)


def validate_light_and_person(path: Path, detector: Callable[[list[np.ndarray]], list[bool]], n_samples: int,
                              min_ratio: float, fail_luma: float, warn_luma: float) -> LightPersonDecision:
    """Sample frames, measure brightness and run ``detector`` (one bool per frame).

    Raises PipelineError for failures; returns the decision (with warnings) otherwise.
    """
    frames = sample_frames(path, n_samples)
    if not frames:
        raise PipelineError("VIDEO_UNREADABLE", {"reason": "no_frames"}, "validating")
    luma = median_luma(frames)
    hits = detector(frames)
    ratio = sum(hits) / len(frames)
    dec = decide_light_and_person(luma, ratio, min_ratio, fail_luma, warn_luma, len(frames), int(sum(hits)))
    log.info("validation_light_person", extra={"luma": round(luma, 1), "detected_ratio": round(ratio, 3)})
    if dec.error_code:
        raise PipelineError(dec.error_code, dec.details, "validating")
    return dec
