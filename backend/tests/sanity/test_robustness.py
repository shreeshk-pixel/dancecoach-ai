"""ROB-01..04 (Section 7) on synthetic landmark sequences (simulated conditions, not real recordings).

Each test perturbs a copy of the reference routine and checks the score stays high (the
perturbation is not a dance error) while a genuinely different move still scores lower.
Values are printed with pytest -s and recorded in the Phase 3B report.
"""

import numpy as np
import pytest

from dancecoach import synthetic
from dancecoach.pipeline import analyse_poses
from dancecoach.pose_types import PoseSequence

SLUG, BPM = "demo-step-touch", 110.0


def _ref():
    return synthetic.routine_sequence(SLUG)


def _score(seq):
    c = analyse_poses(seq, _ref(), ref_bpm=BPM, full=True)
    return c.overall, {m.key: m.score for m in c.metrics}


def _diff():
    return _score(synthetic.routine_sequence("demo-squat-reach"))[0]


def test_low_light_jitter_and_low_confidence():
    """Low light -> noisier landmarks and lower visibility (simulated)."""
    s = synthetic.routine_sequence(SLUG, noise_std=0.006, seed=11)
    rng = np.random.default_rng(11)
    lm = s.landmarks.copy()
    lm[:, :, 3] = rng.uniform(0.35, 0.95, lm.shape[:2])  # ~25% of points below the 0.5 visibility cut
    ov, m = _score(PoseSequence(lm, s.fps, s.width, s.height))
    print(f"ROB-01 low light (noise 0.006, random visibility): overall={ov} {m}; different move={_diff()}")
    assert ov >= 80 and ov > _diff() + 15


@pytest.mark.parametrize("frac", [0.15, 0.30])
def test_partial_occlusion(frac):
    """Right arm occluded (NaN landmarks) for a fraction of frames, in blocks."""
    s = synthetic.routine_sequence(SLUG)
    lm = s.landmarks.copy()
    n = len(lm)
    rng = np.random.default_rng(5)
    hidden = np.zeros(n, bool)
    while hidden.mean() < frac:
        st = rng.integers(0, n - 10)
        hidden[st:st + int(rng.integers(3, 12))] = True
    lm[np.ix_(hidden, [12, 14, 16, 18, 20, 22])] = np.nan
    ov, m = _score(PoseSequence(lm, s.fps, s.width, s.height))
    print(f"ROB-02 occlusion {frac:.0%} right arm: overall={ov} {m}")
    assert ov >= 85 and 0 <= ov <= 100


@pytest.mark.parametrize("scale", [0.5, 1.6])
def test_camera_distance(scale):
    """Dancer farther away (smaller) or closer (bigger), and off-centre."""
    s = synthetic.routine_sequence(SLUG)
    lm = s.landmarks.copy()
    lm[:, :, 0] = (lm[:, :, 0] - 0.5) * scale + 0.42
    lm[:, :, 1] = (lm[:, :, 1] - 0.5) * scale + 0.5
    ov, m = _score(PoseSequence(lm, s.fps, s.width, s.height))
    print(f"ROB-03 camera distance scale {scale}: overall={ov}")
    assert ov >= 98


@pytest.mark.parametrize("limbs,torso", [(1.2, 1.0), (0.85, 1.1), (1.0, 0.8)])
def test_body_proportions(monkeypatch, limbs, torso):
    """Different body proportions: longer/shorter limbs and torso, same movement."""
    for name in ("UPPER_ARM", "FOREARM", "THIGH", "SHIN"):
        monkeypatch.setattr(synthetic, name, getattr(synthetic, name) * limbs)
    monkeypatch.setattr(synthetic, "TORSO", synthetic.TORSO * torso)
    s = synthetic.routine_sequence(SLUG)
    monkeypatch.undo()
    ov, m = _score(s)
    print(f"ROB-04 limbs x{limbs} torso x{torso}: overall={ov} {m}")
    assert ov >= 85
