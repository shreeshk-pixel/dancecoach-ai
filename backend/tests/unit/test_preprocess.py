"""UT-NORM-01/02, UT-GAP-01, UT-SMOOTH-01, UT-RESAMP-01."""

import numpy as np
import pytest

from dancecoach import synthetic
from dancecoach.config import PreprocessConfig
from dancecoach.pose_types import PoseSequence
from dancecoach.preprocess import interpolate_gaps, mirror_lr, preprocess, resample, smooth


def _seq(**kw):
    return synthetic.routine_sequence("demo-step-touch", duration_s=3.0, fps=30.0, **kw)


def test_translation_and_scale_invariance():
    base = _seq()
    lm = base.landmarks.copy()
    lm2 = lm.copy()
    lm2[..., 0] = lm[..., 0] * 0.6 + 0.1   # scale + shift (x)
    lm2[..., 1] = lm[..., 1] * 0.6 + 0.2   # same scale (y)
    a = preprocess(base).xyz
    b = preprocess(PoseSequence(lm2, base.fps, base.width, base.height)).xyz
    assert np.nanmax(np.abs(a[..., :2] - b[..., :2])) < 1e-6


def test_hip_midpoint_is_origin_and_torso_is_unit():
    n = preprocess(_seq())
    hip = (n.xyz[:, 23, :2] + n.xyz[:, 24, :2]) / 2
    sh = (n.xyz[:, 11, :2] + n.xyz[:, 12, :2]) / 2
    assert np.allclose(hip, 0, atol=1e-6)
    assert np.isclose(np.median(np.linalg.norm(sh - hip, axis=1)), 1.0, atol=1e-6)


def test_mirror_twice_is_identity():
    n = preprocess(_seq())
    m, v = mirror_lr(n.xyz, n.valid)
    m2, v2 = mirror_lr(m, v)
    assert np.allclose(m2, n.xyz, equal_nan=True) and (v2 == n.valid).all()
    assert np.allclose(m[:, 11, 0], -n.xyz[:, 12, 0])


def test_short_gap_interpolated_long_gap_flagged():
    t = 30
    xyz = np.tile(np.linspace(0, 1, t)[:, None, None], (1, 33, 3))
    valid = np.ones((t, 33), bool)
    valid[5:8, 0] = False     # 3-frame gap
    valid[12:25, 1] = False   # 13-frame gap
    xyz[~valid] = np.nan
    out, v = interpolate_gaps(xyz, valid, max_gap=5)
    assert v[5:8, 0].all() and np.allclose(out[5:8, 0, 0], np.linspace(0, 1, t)[5:8])
    assert not v[12:25, 1].any() and np.isnan(out[12:25, 1]).all()


def test_savgol_reduces_jitter_and_short_clip_fallback():
    rng = np.random.default_rng(1)
    t = 90
    clean = np.sin(np.linspace(0, 4 * np.pi, t))
    xyz = np.tile(clean[:, None, None], (1, 33, 3)) + rng.normal(0, 0.05, (t, 33, 3))
    valid = np.ones((t, 33), bool)
    sm = smooth(xyz, valid, 9, 2)
    assert np.var(sm[:, 0, 0] - clean) < 0.5 * np.var(xyz[:, 0, 0] - clean)
    tiny = xyz[:2]
    assert np.array_equal(smooth(tiny, valid[:2], 9, 2), tiny)  # too short -> unchanged, no error
    five = smooth(xyz[:5], valid[:5], 9, 2)  # window shrinks to 5
    assert five.shape == (5, 33, 3)


@pytest.mark.parametrize("src_fps,dst_fps,seconds", [(30, 15, 4.0), (25, 15, 3.0), (60, 30, 2.0), (24, 30, 2.5)])
def test_resample_frame_count(src_fps, dst_fps, seconds):
    t = int(src_fps * seconds)
    xyz = np.random.default_rng(0).random((t, 33, 3))
    out, v = resample(xyz, np.ones((t, 33), bool), src_fps, dst_fps)
    assert abs(out.shape[0] - dst_fps * seconds) <= 1
    assert v.all()


def test_preprocess_default_fps_and_empty_raises():
    n = preprocess(_seq(), PreprocessConfig(target_fps=15))
    assert n.fps == 15 and abs(n.frame_count - 45) <= 1
    with pytest.raises(ValueError):
        preprocess(PoseSequence(np.full((3, 33, 4), np.nan), 30, 640, 480))


def test_pose_json_roundtrip(tmp_path):
    s = _seq()
    s.landmarks[3] = np.nan
    s.save_json(tmp_path / "p.json")
    s2 = PoseSequence.load_json(tmp_path / "p.json")
    assert s2.frame_count == s.frame_count and np.isnan(s2.landmarks[3]).all()
    assert np.allclose(s2.landmarks[0], s.landmarks[0], atol=1e-5)
