"""Pose extraction with MediaPipe Tasks ``PoseLandmarker`` (VIDEO running mode).

The model file (``pose_landmarker_lite.task`` by default) is loaded from a local path; no
network access happens during extraction. Frames never leave the process.
"""

from __future__ import annotations

import logging
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from .errors import PipelineError
from .pose_types import PoseSequence

log = logging.getLogger(__name__)

MODEL_URLS = {
    v: f"https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_{v}/float16/latest/pose_landmarker_{v}.task"
    for v in ("lite", "full", "heavy")
}

ProgressCb = Callable[[float], None]


def model_path_for(models_dir: Path, variant: str = "lite") -> Path:
    """Expected local path of the model file."""
    return Path(models_dir) / f"pose_landmarker_{variant}.task"


def download_model(models_dir: Path, variant: str = "lite") -> Path:
    """Download the official MediaPipe pose model once (this is the only network call; no user data)."""
    dst = model_path_for(models_dir, variant)
    if dst.exists() and dst.stat().st_size > 0:
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".part")
    log.info("downloading_pose_model", extra={"variant": variant})
    urllib.request.urlretrieve(MODEL_URLS[variant], tmp)  # noqa: S310 - fixed official URL
    tmp.replace(dst)
    return dst


class PoseExtractor:
    """Wraps MediaPipe PoseLandmarker. Use as a context manager so native resources are closed."""

    def __init__(self, model_path: Path, max_fps: float = 30.0, min_detection_confidence: float = 0.5) -> None:
        if not Path(model_path).exists():
            raise PipelineError("PIPELINE_ERROR", {"reason": "pose_model_missing", "path_name": Path(model_path).name})
        self.model_path = Path(model_path)
        self.max_fps = max_fps
        self.min_conf = min_detection_confidence
        self._video = None
        self._image = None

    def _make(self, mode: str):
        from mediapipe.tasks.python import BaseOptions, vision  # imported lazily (slow import)

        opts = vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(self.model_path)),
            running_mode=vision.RunningMode.VIDEO if mode == "video" else vision.RunningMode.IMAGE,
            num_poses=1,
            min_pose_detection_confidence=self.min_conf,
        )
        return vision.PoseLandmarker.create_from_options(opts)

    def close(self) -> None:
        """Release native landmarker objects."""
        for lm in (self._video, self._image):
            if lm is not None:
                lm.close()
        self._video = self._image = None

    def release_image(self) -> None:
        """Close only the IMAGE-mode landmarker (frees native model memory)."""
        if self._image is not None:
            self._image.close()
            self._image = None

    def release_video(self) -> None:
        """Close only the VIDEO-mode landmarker (frees native model memory)."""
        if self._video is not None:
            self._video.close()
            self._video = None

    def __enter__(self) -> "PoseExtractor":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @staticmethod
    def _to_array(result) -> np.ndarray:
        out = np.full((33, 4), np.nan)
        if result.pose_landmarks:
            for i, p in enumerate(result.pose_landmarks[0][:33]):
                vis = p.visibility if p.visibility is not None else 1.0
                out[i] = (p.x, p.y, p.z, vis)
        return out

    def detect_people(self, frames_bgr: list[np.ndarray]) -> list[bool]:
        """IMAGE-mode detection on independent sampled frames (used by validation)."""
        import mediapipe as mp

        if self._image is None:
            self._image = self._make("image")
        hits = []
        for f in frames_bgr:
            img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(f, cv2.COLOR_BGR2RGB))
            hits.append(bool(self._image.detect(img).pose_landmarks))
        return hits

    def extract(self, video_path: Path, progress: ProgressCb | None = None) -> PoseSequence:
        """Extract 33 landmarks per processed frame. Frames above ``max_fps`` are skipped evenly."""
        import mediapipe as mp

        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            raise PipelineError("VIDEO_UNREADABLE", {"reason": "cannot_open"}, "pose_extraction")
        src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if not np.isfinite(src_fps) or src_fps <= 0 or src_fps > 240:
            src_fps = 30.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        step = max(1, int(round(src_fps / self.max_fps))) if src_fps > self.max_fps * 1.05 else 1
        out_fps = src_fps / step
        if self._video is None:
            self._video = self._make("video")
        frames, idx, w, h = [], 0, 0, 0
        t0 = time.perf_counter()
        try:
            while True:
                ok = cap.grab()
                if not ok:
                    break
                if idx % step == 0:
                    ok, f = cap.retrieve()
                    if not ok:
                        break
                    h, w = f.shape[:2]
                    img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(f, cv2.COLOR_BGR2RGB))
                    res = self._video.detect_for_video(img, int(round(idx * 1000.0 / src_fps)))
                    frames.append(self._to_array(res))
                    if progress and total > 0 and len(frames) % 15 == 0:
                        progress(min(1.0, idx / total))
                idx += 1
        finally:
            cap.release()
        if not frames:
            raise PipelineError("VIDEO_UNREADABLE", {"reason": "no_frames"}, "pose_extraction")
        dt = time.perf_counter() - t0
        log.info("pose_extracted", extra={"frames": len(frames), "seconds": round(dt, 3),
                                          "fps_processed": round(len(frames) / dt, 2) if dt else None})
        return PoseSequence(np.stack(frames), out_fps, w, h, idx)


def landmarks_from_image(extractor: "PoseExtractor", frame_bgr: np.ndarray) -> np.ndarray:
    """IMAGE-mode landmarks for one in-memory frame (live mode). The frame is not stored anywhere."""
    import mediapipe as mp

    if extractor._image is None:
        extractor._image = extractor._make("image")
    img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
    return PoseExtractor._to_array(extractor._image.detect(img))
