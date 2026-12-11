"""Scoring and preprocessing configuration dataclasses.

All numeric thresholds are design parameters marked PLACEHOLDER in docs/phase2-design.md
until calibrated against real recordings (ROB-01 / human-rating study).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Difficulty(str, Enum):
    """Difficulty modes; they only change the angle tolerance bands."""

    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    PRO = "pro"


@dataclass(frozen=True)
class Band:
    """Angle-deviation band edges in degrees: <= yellow is green, <= red is yellow, else red."""

    yellow: float
    red: float


# Phase 3B calibration (synthetic sanity set only, still PLACEHOLDER until real-clip/human-rating study).
# 3A values were 20/35, 15/30, 10/20 and let clearly different moves score 53-70 on posture.
DIFFICULTY_BANDS: dict[Difficulty, Band] = {
    Difficulty.BEGINNER: Band(yellow=15.0, red=30.0),
    Difficulty.INTERMEDIATE: Band(yellow=10.0, red=22.0),
    Difficulty.PRO: Band(yellow=6.0, red=15.0),
}

# Default spec weights (25/20/20/15/20). In 3A only posture is computed, so the overall
# score renormalises to posture alone (weights of unavailable metrics -> 0, rest / sum).
DEFAULT_WEIGHTS: dict[str, float] = {
    "posture": 0.25,
    "synchronization": 0.20,
    "body_movement": 0.20,
    "rhythm": 0.15,
    "balance": 0.20,
}


@dataclass(frozen=True)
class Tolerance:
    """Per-difficulty (good, bad) edges for the 3B metrics (PLACEHOLDER, calibrated on synthetic data only).

    ``ramp(x, good, bad)`` = 1 when x <= good, 0 when x >= bad, linear in between.
    """

    dtw_cost: tuple[float, float]      # normalised DTW distance, torso units (Synchronization)
    lag_s: tuple[float, float]         # median |local lag|, seconds (Synchronization)
    pose_cos_floor: float              # limb-direction cosine mapped floor..1 -> 0..1 (Body movement)
    vel_cos_floor: float               # trajectory cosine mapped floor..1 -> 0..1 (Body movement)
    beat_tol_s: float                  # |peak - beat| giving zero credit (Rhythm)
    sway: tuple[float, float]          # RMS hip-path deviation, torso units (Balance)
    lean_deg: tuple[float, float]      # mean excess |torso lean| vs reference, degrees (Balance)
    foot_speed: tuple[float, float]    # excess standing-ankle speed, torso units / s (Balance)


TOLERANCES: dict[Difficulty, Tolerance] = {
    Difficulty.BEGINNER: Tolerance((0.10, 0.45), (0.20, 0.70), 0.55, 0.0, 0.25, (0.15, 0.60), (6.0, 25.0), (0.25, 1.2)),
    Difficulty.INTERMEDIATE: Tolerance((0.07, 0.35), (0.12, 0.50), 0.65, 0.15, 0.18, (0.10, 0.45), (4.0, 18.0), (0.15, 0.9)),
    Difficulty.PRO: Tolerance((0.05, 0.25), (0.08, 0.35), 0.75, 0.30, 0.12, (0.07, 0.30), (3.0, 12.0), (0.10, 0.6)),
}


def ramp(x, good: float, bad: float):
    """Linear 1 -> 0 map between ``good`` and ``bad`` (vectorised; NaN stays NaN)."""
    import numpy as np

    x = np.asarray(x, dtype=np.float64)
    return np.clip((bad - x) / (bad - good), 0.0, 1.0)


def normalise_weights(weights: dict[str, float] | None) -> dict[str, float]:
    """Validate custom weights (unknown keys rejected, negatives rejected) and scale them to sum 1."""
    if not weights:
        return dict(DEFAULT_WEIGHTS)
    bad = set(weights) - set(DEFAULT_WEIGHTS)
    if bad:
        raise ValueError(f"unknown metric weight(s): {sorted(bad)}")
    full = {k: float(weights.get(k, 0.0)) for k in DEFAULT_WEIGHTS}
    if any(v < 0 or v != v for v in full.values()):
        raise ValueError("weights must be non-negative numbers")
    total = sum(full.values())
    if total <= 0:
        raise ValueError("weights must not all be zero")
    return {k: v / total for k, v in full.items()}


@dataclass(frozen=True)
class PreprocessConfig:
    """Parameters for :mod:`dancecoach.preprocess`."""

    target_fps: float = 15.0
    visibility_threshold: float = 0.5
    max_gap_s: float = 0.5
    savgol_window: int = 9
    savgol_polyorder: int = 2


@dataclass(frozen=True)
class ScoringConfig:
    """Parameters for :mod:`dancecoach.metrics`."""

    bands: dict[Difficulty, Band] = field(default_factory=lambda: dict(DIFFICULTY_BANDS))
    weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    tolerances: dict[Difficulty, Tolerance] = field(default_factory=lambda: dict(TOLERANCES))
    dtw_method: str = "exact"          # "exact" (Sakoe-Chiba banded) or "fastdtw"
    dtw_window_frac: float = 0.15      # PLACEHOLDER band radius as a fraction of the longer clip
    dtw_min_window_s: float = 1.0      # PLACEHOLDER minimum band radius in seconds
    max_problem_moments: int = 8
    min_valid_fraction: float = 0.2  # PLACEHOLDER: below this, posture is INSUFFICIENT_LANDMARKS
