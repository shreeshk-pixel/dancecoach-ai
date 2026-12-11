"""UT-POSE-01..03 with the real MediaPipe model (skipped if the model file is absent)."""

import socket

import numpy as np
import pytest

from dancecoach.errors import PipelineError
from dancecoach.pose_extractor import PoseExtractor
from tests.conftest import MEDIA, MODEL, requires_model, requires_real_clip, write_clip


def test_missing_model_raises(tmp_path):
    with pytest.raises(PipelineError):
        PoseExtractor(tmp_path / "nope.task")


@requires_model
def test_blank_clip_shape_and_no_detection(tmp_path, monkeypatch):
    clip = write_clip(tmp_path / "b.mp4", 2)

    def no_net(*a, **k):
        raise AssertionError("network access attempted during extraction")

    monkeypatch.setattr(socket.socket, "connect", no_net)  # UT-POSE-02
    with PoseExtractor(MODEL) as ex:
        seq = ex.extract(clip)
        hits = ex.detect_people([np.full((240, 320, 3), 128, np.uint8)] * 3)
    assert seq.landmarks.shape == (60, 33, 4)
    assert seq.detected_ratio == 0.0 and hits == [False, False, False]


@requires_model
@requires_real_clip
def test_real_clip_detects_person():
    with PoseExtractor(MODEL) as ex:
        seq = ex.extract(MEDIA / "real_8s.mp4")
    assert seq.landmarks.shape[1:] == (33, 4)
    assert seq.detected_ratio > 0.5
    det = seq.landmarks[seq.detected]
    assert np.nanmin(det[..., 3]) >= 0 and np.nanmax(det[..., 3]) <= 1
