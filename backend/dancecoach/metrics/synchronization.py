"""Synchronization metric: DTW distance plus local time lag.

    S_cost = ramp(d_norm, cost_good, cost_bad)       d_norm = normalised DTW distance (torso units)
    S_lag  = ramp(median |lag_i|, lag_good, lag_bad) lag_i = local lag (s) vs the tempo-normalised diagonal
    Synchronization = 100 * (0.5 * S_cost + 0.5 * S_lag)          in [0, 100] by construction

Edges depend on difficulty (``config.TOLERANCES``, PLACEHOLDER). The lag is measured relative
to the slanted diagonal, so a uniformly faster/slower clip is not penalised here (the Rhythm
metric checks the absolute tempo against the music); the tempo ratio is reported in ``detail``.
"""

from __future__ import annotations

import numpy as np

from ..aligner import AlignmentResult
from ..config import Tolerance, ramp
from .overall import MetricResult


def synchronization_score(al: AlignmentResult, tol: Tolerance) -> MetricResult:
    s_cost = float(ramp(al.normalized_distance, *tol.dtw_cost))
    s_lag = float(ramp(al.median_abs_lag_s, *tol.lag_s))
    score = float(np.clip(100.0 * (0.5 * s_cost + 0.5 * s_lag), 0, 100))
    detail = al.summary() | {"cost_component": round(100 * s_cost, 2), "lag_component": round(100 * s_lag, 2)}
    return MetricResult("synchronization", round(score, 2), True, detail=detail)
