"""Posture metric: joint-angle difference between learner and reference.

Per joint-frame absolute deviation d (degrees; spine uses signed lean) is mapped to a
0-100 sub-score with the difficulty's (yellow, red) band edges (PLACEHOLDER values):

    s(d) = 100                              if d <= yellow
         = 100 - 50 * (d - yellow)/(red - yellow)   if yellow < d <= red
         = 50  - 50 * (d - red)/red         if red < d <= 2*red
         = 0                                otherwise

Posture = mean over joints of (mean over valid frames of s). Bounded to [0, 100] by
construction. Wider bands (beginner) give >= the score of narrower bands (pro) for the
same deviations because s is non-increasing in d and non-decreasing in the band edges.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..config import Band
from ..skeleton import JOINTS

JOINT_GROUPS: dict[str, list[str]] = {
    "spine": ["spine"],
    "shoulders": ["left_shoulder", "right_shoulder"],
    "elbows": ["left_elbow", "right_elbow"],
    "hips": ["left_hip", "right_hip"],
    "knees": ["left_knee", "right_knee"],
}


@dataclass
class JointStat:
    """Summary of one joint's deviation over the clip (matches the joint_stats table)."""

    mean_dev: float
    max_dev: float
    pct_yellow: float
    pct_red: float
    score: float


@dataclass
class PostureResult:
    """Posture metric output."""

    score: float | None
    available: bool
    reason_code: str | None
    joint_stats: dict[str, JointStat] = field(default_factory=dict)
    deviations: np.ndarray | None = None  # (T, J) absolute deviation in degrees, NaN where invalid
    severity: np.ndarray | None = None  # (T, J) 0 green, 1 yellow, 2 red, -1 unknown
    valid_fraction: float = 0.0

    def by_group(self) -> dict[str, float]:
        """Mean deviation (degrees) per joint group, for the results detail block."""
        out = {}
        for g, names in JOINT_GROUPS.items():
            vals = [self.joint_stats[n].mean_dev for n in names if n in self.joint_stats]
            if vals:
                out[g] = round(float(np.mean(vals)), 2)
        return out


def time_normalise(ref: np.ndarray, n: int) -> np.ndarray:
    """Linearly stretch/compress a (T, ...) series to ``n`` frames (uniform time scaling).

    Phase 3A placeholder for alignment; Phase 3B replaces this with banded DTW.
    NaNs are interpolated over per column where possible.
    """
    ref = np.asarray(ref, dtype=np.float64)
    t = ref.shape[0]
    if t == n:
        return ref.copy()
    flat = ref.reshape(t, -1)
    src = np.linspace(0.0, 1.0, t)
    dst = np.linspace(0.0, 1.0, n)
    out = np.full((n, flat.shape[1]), np.nan)
    for c in range(flat.shape[1]):
        ok = np.isfinite(flat[:, c])
        if ok.sum() >= 2:
            out[:, c] = np.interp(dst, src[ok], flat[ok, c])
        elif ok.sum() == 1:
            out[:, c] = flat[ok, c][0]
    return out.reshape((n, *ref.shape[1:]))


def subscore(dev: np.ndarray, band: Band) -> np.ndarray:
    """Map absolute deviations (degrees) to 0-100 sub-scores with the piecewise-linear rule."""
    d = np.asarray(dev, dtype=np.float64)
    y, r = band.yellow, band.red
    s = np.where(
        d <= y, 100.0,
        np.where(d <= r, 100.0 - 50.0 * (d - y) / (r - y),
                 np.where(d <= 2 * r, 50.0 - 50.0 * (d - r) / r, 0.0)),
    )
    return np.where(np.isfinite(d), s, np.nan)


def severity_of(dev: np.ndarray, band: Band) -> np.ndarray:
    """0 = green (<= yellow), 1 = yellow (<= red), 2 = red, -1 = unknown (NaN)."""
    d = np.asarray(dev, dtype=np.float64)
    sev = np.where(d <= band.yellow, 0, np.where(d <= band.red, 1, 2))
    return np.where(np.isfinite(d), sev, -1).astype(int)


def angle_deviation(user: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """Absolute angle difference (degrees), same shape as inputs."""
    return np.abs(np.asarray(user, dtype=np.float64) - np.asarray(ref, dtype=np.float64))


def posture_score(user_angles: np.ndarray, ref_angles: np.ndarray, band: Band,
                  min_valid_fraction: float = 0.2) -> PostureResult:
    """Compare learner and reference joint angles that are already on the same time base.

    Args:
        user_angles: (T, J) learner angles.
        ref_angles: (T, J) reference angles aligned to the learner frames.
        band: difficulty band edges.
        min_valid_fraction: minimum fraction of valid joint-frames, else INSUFFICIENT_LANDMARKS.
    """
    if user_angles.shape != ref_angles.shape:
        raise ValueError(f"shape mismatch {user_angles.shape} vs {ref_angles.shape}")
    dev = angle_deviation(user_angles, ref_angles)
    valid = np.isfinite(dev)
    frac = float(valid.mean()) if dev.size else 0.0
    sev = severity_of(dev, band)
    if frac < min_valid_fraction:
        return PostureResult(None, False, "INSUFFICIENT_LANDMARKS", {}, dev, sev, frac)
    sub = subscore(dev, band)
    stats: dict[str, JointStat] = {}
    joint_scores = []
    for j, name in enumerate(JOINTS[: dev.shape[1]]):
        v = valid[:, j]
        if not v.any():
            continue
        dj = dev[v, j]
        js = float(np.mean(sub[v, j]))
        joint_scores.append(js)
        stats[name] = JointStat(
            mean_dev=round(float(dj.mean()), 3),
            max_dev=round(float(dj.max()), 3),
            pct_yellow=round(float(np.mean(sev[v, j] == 1)), 4),
            pct_red=round(float(np.mean(sev[v, j] == 2)), 4),
            score=round(js, 2),
        )
    score = float(np.clip(np.mean(joint_scores), 0.0, 100.0))
    return PostureResult(round(score, 2), True, None, stats, dev, sev, frac)
