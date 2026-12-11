"""Container type for a pose sequence and its JSON (de)serialisation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .skeleton import NUM_LANDMARKS


@dataclass
class PoseSequence:
    """Raw per-frame landmarks.

    Attributes:
        landmarks: float array (T, 33, 4) = (x, y, z, visibility); x, y normalised to [0, 1] by
            image width/height as MediaPipe returns them. Frames without a detection are NaN.
        fps: frames per second of ``landmarks`` (source FPS, possibly capped).
        width: source image width in pixels (used to correct the aspect ratio).
        height: source image height in pixels.
        source_frame_count: frames in the source video (before any FPS cap).
    """

    landmarks: np.ndarray
    fps: float
    width: int
    height: int
    source_frame_count: int | None = None

    def __post_init__(self) -> None:
        self.landmarks = np.asarray(self.landmarks, dtype=np.float64)
        if self.landmarks.ndim != 3 or self.landmarks.shape[1:] != (NUM_LANDMARKS, 4):
            raise ValueError(f"landmarks must be (T, 33, 4), got {self.landmarks.shape}")
        if self.fps <= 0:
            raise ValueError("fps must be positive")

    @property
    def frame_count(self) -> int:
        """Number of frames in the sequence."""
        return int(self.landmarks.shape[0])

    @property
    def duration_s(self) -> float:
        """Duration in seconds."""
        return self.frame_count / self.fps

    @property
    def detected(self) -> np.ndarray:
        """Bool array (T,) - True where a person was detected in that frame."""
        return ~np.isnan(self.landmarks[:, :, 0]).all(axis=1)

    @property
    def detected_ratio(self) -> float:
        """Fraction of frames with a detection (0 for empty sequences)."""
        return float(self.detected.mean()) if self.frame_count else 0.0

    def to_dict(self) -> dict:
        """Serialise to a JSON-friendly dict (NaN -> null)."""
        lm = np.round(self.landmarks, 5).tolist()
        lm = [[[None if (v != v) else v for v in p] for p in f] for f in lm]
        return {
            "format": "dancecoach.pose.v1",
            "fps": self.fps,
            "width": self.width,
            "height": self.height,
            "source_frame_count": self.source_frame_count,
            "landmarks": lm,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PoseSequence":
        """Inverse of :meth:`to_dict`."""
        arr = np.array(
            [[[np.nan if v is None else v for v in p] for p in f] for f in d["landmarks"]],
            dtype=np.float64,
        ).reshape(-1, NUM_LANDMARKS, 4)
        return cls(arr, float(d["fps"]), int(d["width"]), int(d["height"]), d.get("source_frame_count"))

    def save_json(self, path: Path) -> None:
        """Write the sequence as JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), separators=(",", ":")), encoding="utf-8")

    @classmethod
    def load_json(cls, path: Path) -> "PoseSequence":
        """Read a sequence written by :meth:`save_json`."""
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
