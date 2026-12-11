"""UT-MET-POS-01, UT-MET-BND-01, UT-MET-DIF-01, UT-MET-OVR-01, UT-CFG-01."""

import re
from pathlib import Path

import numpy as np
import pytest

from dancecoach.config import DEFAULT_WEIGHTS, DIFFICULTY_BANDS, Difficulty
from dancecoach.metrics import MetricResult, overall_score, posture_score, time_normalise
from dancecoach.metrics.overall import effective_weights
from dancecoach.metrics.posture import severity_of, subscore

BAND = DIFFICULTY_BANDS[Difficulty.INTERMEDIATE]


def test_identical_angles_score_100():
    a = np.random.default_rng(0).uniform(0, 180, (60, 9))
    r = posture_score(a, a.copy(), BAND)
    assert r.score == 100.0 and r.available
    assert all(s.mean_dev == 0 for s in r.joint_stats.values())


def test_perturbing_one_joint_lowers_score_monotonically():
    a = np.full((60, 9), 90.0)
    prev = 101.0
    for err in [0, 10, 20, 30, 45, 60, 90]:
        u = a.copy()
        u[:, 3] += err
        s = posture_score(u, a, BAND).score
        assert s <= prev
        prev = s
    assert prev < 100.0


@pytest.mark.parametrize("seed", range(20))
def test_score_bounds_random(seed):
    rng = np.random.default_rng(seed)
    u = rng.uniform(-200, 400, (40, 9))
    r = rng.uniform(-200, 400, (40, 9))
    u[rng.random(u.shape) < 0.3] = np.nan
    res = posture_score(u, r, BAND)
    assert res.score is None or 0.0 <= res.score <= 100.0
    ov, _ = overall_score([MetricResult("posture", res.score, res.available)], DEFAULT_WEIGHTS) if res.available else (50, None)
    assert 0 <= ov <= 100


def test_subscore_shape():
    s = subscore(np.array([0, BAND.yellow, BAND.red, 2 * BAND.red, 90, np.nan]), BAND)  # 3B bands
    assert np.allclose(s[:5], [100, 100, 50, 0, 0]) and np.isnan(s[5])
    assert list(severity_of(np.array([BAND.yellow - 1, BAND.yellow + 1, BAND.red + 1, np.nan]), BAND)) == [0, 1, 2, -1]


@pytest.mark.parametrize("err", [5, 12, 18, 25, 33, 50])
def test_difficulty_ordering_same_error(err):
    a = np.full((30, 9), 90.0)
    u = a + err
    scores = {d: posture_score(u, a, DIFFICULTY_BANDS[d]).score for d in Difficulty}
    assert scores[Difficulty.BEGINNER] >= scores[Difficulty.INTERMEDIATE] >= scores[Difficulty.PRO]


def test_insufficient_landmarks():
    u = np.full((30, 9), np.nan)
    r = posture_score(u, np.zeros((30, 9)), BAND)
    assert not r.available and r.reason_code == "INSUFFICIENT_LANDMARKS" and r.score is None


def test_overall_renormalises_weights():
    eff = effective_weights({"posture": True}, DEFAULT_WEIGHTS)
    assert eff["posture"] == pytest.approx(1.0) and sum(eff.values()) == pytest.approx(1.0)
    ov, ms = overall_score([MetricResult("posture", 72.0, True)], DEFAULT_WEIGHTS)
    assert ov == 72.0 and ms[0].weight == 1.0
    ov2, _ = overall_score([MetricResult("posture", 80.0, True), MetricResult("balance", 60.0, True)], DEFAULT_WEIGHTS)
    assert ov2 == pytest.approx(80 * 0.25 / 0.45 + 60 * 0.20 / 0.45, abs=0.01)


def test_time_normalise():
    x = np.arange(10, dtype=float)[:, None]
    y = time_normalise(x, 19)
    assert y.shape == (19, 1) and y[0, 0] == 0 and y[-1, 0] == 9 and np.isclose(y[2, 0], 1.0)


def test_config_sane_and_requirements_pinned():
    assert sum(DEFAULT_WEIGHTS.values()) == pytest.approx(1.0)
    for b in DIFFICULTY_BANDS.values():
        assert 0 < b.yellow < b.red
    req = Path(__file__).resolve().parents[2] / "requirements.txt"
    lines = [ln.strip() for ln in req.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    assert lines and all(re.match(r"^[A-Za-z0-9_.\-\[\]]+==[0-9][^ ]*$", ln) for ln in lines)
