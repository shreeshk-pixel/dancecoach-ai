"""AIST++ pure-NumPy style / pro-form model: loading, ai_insights shape, graceful degradation."""

from __future__ import annotations

import json

import numpy as np
import pytest

from dancecoach.ml import style_form_model as sfm

GENRES = {"gBR", "gPO", "gLO", "gMH", "gLH", "gHO", "gWA", "gKR", "gJS", "gJB"}
SIGNALS = {"timing_lag", "arm_drop", "knee_collapse", "torso_slouch", "low_energy"}


def synthetic_landmarks(frames: int = 180, fps: float = 30.0, seed: int = 0) -> np.ndarray:
    """A moving stick figure in MediaPipe (T, 33, 4) format (normalised x, y, z, visibility)."""
    rng = np.random.default_rng(seed)
    t = np.arange(frames) / fps
    lm = np.zeros((frames, 33, 4))
    lm[..., 3] = 1.0
    cx = 0.5 + 0.03 * np.sin(2 * np.pi * 0.5 * t)
    bounce = 0.01 * np.sin(2 * np.pi * 2.0 * t)
    base = {  # joint index -> (dx, dy) from body centre
        0: (0.0, -0.30), 11: (0.08, -0.20), 12: (-0.08, -0.20), 23: (0.05, 0.0), 24: (-0.05, 0.0),
        25: (0.06, 0.18), 26: (-0.06, 0.18), 27: (0.06, 0.36), 28: (-0.06, 0.36),
    }
    for j, (dx, dy) in base.items():
        lm[:, j, 0] = cx + dx
        lm[:, j, 1] = 0.45 + dy + bounce
    swing = 0.08 * np.sin(2 * np.pi * 1.5 * t)
    lm[:, 13, 0], lm[:, 13, 1] = cx + 0.13 + swing, 0.35 - np.abs(swing)
    lm[:, 14, 0], lm[:, 14, 1] = cx - 0.13 - swing, 0.35 + np.abs(swing)
    lm[:, 15, 0], lm[:, 15, 1] = cx + 0.18 + 2 * swing, 0.40 - 2 * np.abs(swing)
    lm[:, 16, 0], lm[:, 16, 1] = cx - 0.18 - 2 * swing, 0.40 + 2 * np.abs(swing)
    lm[..., :2] += rng.normal(0, 0.002, lm[..., :2].shape)
    return lm


@pytest.fixture(scope="module")
def model():
    m = sfm.get_default_model()
    assert m is not None, "bundled AIST++ models missing from dancecoach/ml/models"
    return m


def test_bundled_model_files_and_metrics_present():
    for name in (sfm.STYLE_MODEL_FILE, sfm.FORM_MODEL_FILE, "aistpp_metrics.json"):
        assert (sfm.MODELS_DIR / name).is_file()
    assert (sfm.MODELS_DIR / sfm.STYLE_MODEL_FILE).stat().st_size < 1_000_000
    metrics = json.loads((sfm.MODELS_DIR / "aistpp_metrics.json").read_text(encoding="utf-8"))
    assert metrics["style_model"]["architecture"].startswith("MLP")


def test_default_model_is_lazy_singleton(model):
    assert sfm.get_default_model() is model
    assert set(model.style.labels) == GENRES
    assert model.form.labels[0] == "clean"


def test_valid_ai_insights_from_mediapipe_array():
    ins = sfm.compute_ai_insights(synthetic_landmarks(), 30.0, 720, 1280)
    assert ins is not None
    assert ins["model"] == "aistpp_mlp_v1"
    assert ins["predicted_style"]["code"] in GENRES and ins["predicted_style"]["label"]
    assert 0.0 <= ins["style_confidence"] <= 1.0
    top3 = ins["top3_styles"]
    assert len(top3) == 3 and {"code", "label", "confidence"} <= set(top3[0])
    confs = [x["confidence"] for x in top3]
    assert confs == sorted(confs, reverse=True) and top3[0]["code"] == ins["predicted_style"]["code"]
    assert 0.0 <= ins["pro_form_similarity"] <= 100.0
    assert {s["signal"] for s in ins["top_form_signals"]} == SIGNALS
    probs = [s["probability"] for s in ins["top_form_signals"]]
    assert probs == sorted(probs, reverse=True)
    assert "84.8%" in ins["experimental_note"] and "experimental" in ins["experimental_note"]
    json.dumps(ins)  # must be JSON-serialisable


def test_matches_raw_model_output(model):
    lm = synthetic_landmarks(seed=3)
    raw = model.analyse(lm, 30.0, "mediapipe", 720, 1280)
    ins = sfm.format_insights(raw)
    assert ins["pro_form_similarity"] == pytest.approx(raw["pro_form_similarity"] * 100, abs=0.06)
    assert ins["top3_styles"][0]["confidence"] == raw["style_top3"][0]["prob"]


def test_short_clip_returns_none_gracefully():
    assert sfm.compute_ai_insights(synthetic_landmarks(frames=10), 30.0) is None  # < 15 frames
    assert sfm.compute_ai_insights(synthetic_landmarks(frames=20), 30.0) is None  # < 2 s usable pose
    assert sfm.compute_ai_insights(np.zeros((0, 33, 4)), 30.0) is None


def test_bad_input_never_raises():
    assert sfm.compute_ai_insights(np.full((90, 33, 4), np.nan), 30.0) is None
    assert sfm.compute_ai_insights(np.zeros((90, 17, 3)), 30.0) is None
    assert sfm.compute_ai_insights("not an array", 30.0) is None


def test_missing_model_files_returns_none(monkeypatch, tmp_path):
    sfm.reset_default_model()
    monkeypatch.setattr(sfm, "MODELS_DIR", tmp_path)
    try:
        assert sfm.get_default_model() is None
        assert sfm.compute_ai_insights(synthetic_landmarks(), 30.0) is None
    finally:
        sfm.reset_default_model()
