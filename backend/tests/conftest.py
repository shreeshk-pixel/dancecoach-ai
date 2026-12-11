"""Shared fixtures: isolated data dir per test, fake/real extractors, generated clips."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from dancecoach import synthetic  # noqa: E402

MEDIA = BACKEND / "tests" / "benchmark_media"
MODEL = BACKEND.parent / "models" / "pose_landmarker_lite.task"


def write_clip(path: Path, seconds: float, fps: int = 30, value: int = 128, size=(320, 240)) -> Path:
    """Write a plain mp4v clip of uniform grey frames (no person)."""
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    for i in range(int(seconds * fps)):
        f = np.full((size[1], size[0], 3), value, np.uint8)
        cv2.circle(f, (10 + i % 300, 120), 8, (value // 2,) * 3, -1)
        vw.write(f)
    vw.release()
    return path


class FakeExtractor:
    """Deterministic stand-in for MediaPipe: returns a synthetic routine as the 'detected' pose."""

    def __init__(self, slug: str = "demo-arm-waves", person: bool = True, seconds: float = 4.0) -> None:
        self.slug, self.person, self.seconds = slug, person, seconds
        self.closed = False

    def detect_people(self, frames):
        return [self.person] * len(frames)

    def extract(self, path, progress=None):
        if progress:
            progress(0.5)
        return synthetic.routine_sequence(self.slug, duration_s=self.seconds, fps=30.0)

    def close(self):
        self.closed = True


@pytest.fixture
def clip_4s(tmp_path) -> Path:
    return write_clip(tmp_path / "clip.mp4", 4)


def make_client(tmp_path, extractor_factory=None, **overrides):
    from fastapi.testclient import TestClient

    from app.core.config import Settings
    from app.main import create_app

    kw = {"data_dir": tmp_path / "data", "models_dir": BACKEND.parent / "models",
          "pose_model_auto_download": False, "log_level": "WARNING", **overrides}
    settings = Settings(**kw)
    app = create_app(settings, extractor_factory)
    return TestClient(app), app


@pytest.fixture
def client_factory(tmp_path):
    clients = []

    def _make(extractor_factory=None, **kw):
        c, app = make_client(tmp_path, extractor_factory, **kw)
        c.__enter__()
        clients.append(c)
        return c, app

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


def wait_done(client, sid: str, timeout: float = 120.0) -> dict:
    t = time.time()
    while time.time() - t < timeout:
        st = client.get(f"/api/v1/analysis/{sid}/status").json()
        if st["status"] in ("done", "failed"):
            return st
        time.sleep(0.1)
    raise TimeoutError(sid)


requires_model = pytest.mark.skipif(not MODEL.exists(), reason="pose model not downloaded")
requires_real_clip = pytest.mark.skipif(not (MEDIA / "real_8s.mp4").exists(),
                                        reason="run scripts/fetch_test_media.py and scripts/make_synthetic_clips.py")
