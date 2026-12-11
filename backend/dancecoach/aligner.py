"""DTW alignment of a learner pose sequence to a reference (Phase 3B).

Default ``method="exact"``: exact DTW restricted to a Sakoe-Chiba band that follows the
*slanted* diagonal ``j = i * (M-1)/(N-1)`` so clips of different length (time-stretched,
faster/slower learner) are handled. Radius = max(window_frac * max(N, M), min_window_s * fps)
frames (PLACEHOLDER constants). Step pattern: (1,0), (0,1), (1,1), symmetric, unit weights.
Deterministic and exact inside the band. ``method="fastdtw"`` uses the ``fastdtw`` package
(Salvador & Chan approximation) as an optional mode.

Frame cost = RMS distance (torso units) between the 12 key landmarks (shoulders, elbows,
wrists, hips, knees, ankles) of two hip-centred, torso-scaled frames.

Outputs: warping path, total and normalised distance (total / path length), per-learner-frame
matched reference index, local time lag (seconds) relative to the tempo-normalised diagonal,
tempo ratio, and the band-hit ratio (fraction of path cells on the band edge).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial.distance import cdist

KEY_LANDMARKS = [11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]

try:  # numba ships with librosa; pure-Python fallback keeps the module importable without it
    from numba import njit
except Exception:  # pragma: no cover
    def njit(*a, **k):  # type: ignore
        def wrap(f):
            return f
        return wrap(a[0]) if a and callable(a[0]) else wrap


@dataclass
class AlignmentResult:
    """DTW alignment between learner (N frames) and reference (M frames)."""

    path: np.ndarray            # (K, 2) int pairs (learner_idx, ref_idx), monotone
    distance: float             # summed frame cost along the path
    normalized_distance: float  # distance / K (mean RMS landmark distance, torso units)
    ref_index: np.ndarray       # (N,) reference frame matched to each learner frame
    lag_s: np.ndarray           # (N,) local lag in seconds (+ = learner late) vs tempo-normalised diagonal
    abs_lag_s: np.ndarray       # (N,) raw lag t_learner - t_ref_matched in seconds
    fps: float
    tempo_ratio: float          # learner duration / reference duration
    band_radius: int
    band_hit_ratio: float
    method: str

    @property
    def mean_lag_s(self) -> float:
        return float(np.mean(self.lag_s))

    @property
    def median_abs_lag_s(self) -> float:
        return float(np.median(np.abs(self.lag_s)))

    @property
    def max_abs_lag_s(self) -> float:
        return float(np.max(np.abs(self.lag_s)))

    def aligned(self, ref_array: np.ndarray) -> np.ndarray:
        """Index a reference array (M, ...) onto the learner time base -> (N, ...)."""
        return np.asarray(ref_array)[self.ref_index]

    def summary(self) -> dict:
        return {"method": self.method, "dtw_distance_norm": round(self.normalized_distance, 4),
                "mean_lag_ms": round(self.mean_lag_s * 1000), "median_abs_lag_ms": round(self.median_abs_lag_s * 1000),
                "max_abs_lag_ms": round(self.max_abs_lag_s * 1000), "tempo_ratio": round(self.tempo_ratio, 3),
                "band_radius_frames": self.band_radius, "band_hit_ratio": round(self.band_hit_ratio, 4),
                "path_length": int(len(self.path))}


def pose_features(xyz: np.ndarray) -> np.ndarray:
    """(T, 33, >=2) normalised pose -> (T, 24) feature matrix; NaNs filled along time, then 0."""
    f = np.asarray(xyz, dtype=np.float64)[:, KEY_LANDMARKS, :2].reshape(len(xyz), -1).copy()
    idx = np.arange(len(f))
    for c in range(f.shape[1]):
        ok = np.isfinite(f[:, c])
        if ok.all():
            continue
        f[:, c] = np.interp(idx, idx[ok], f[ok, c]) if ok.any() else 0.0
    return f


def band_mask_bounds(n: int, m: int, radius: int) -> tuple[np.ndarray, np.ndarray]:
    """Per learner row i, inclusive [lo, hi] reference columns of the slanted Sakoe-Chiba band."""
    centre = np.arange(n) * ((m - 1) / max(1, n - 1))
    lo = np.clip(np.floor(centre - radius), 0, m - 1).astype(np.int64)
    hi = np.clip(np.ceil(centre + radius), 0, m - 1).astype(np.int64)
    return lo, hi


@njit(cache=True)
def _dtw_band(cost, lo, hi):  # pragma: no cover - compiled
    n, m = cost.shape
    inf = 1e300
    acc = np.full((n, m), inf)
    for i in range(n):
        for j in range(lo[i], hi[i] + 1):
            c = cost[i, j]
            if i == 0 and j == 0:
                acc[i, j] = c
                continue
            best = inf
            if i > 0 and j > 0 and acc[i - 1, j - 1] < best:
                best = acc[i - 1, j - 1]
            if i > 0 and acc[i - 1, j] < best:
                best = acc[i - 1, j]
            if j > 0 and acc[i, j - 1] < best:
                best = acc[i, j - 1]
            acc[i, j] = c + best
    # backtrack
    path = np.empty((n + m, 2), np.int64)
    k = 0
    i, j = n - 1, m - 1
    while True:
        path[k, 0] = i
        path[k, 1] = j
        k += 1
        if i == 0 and j == 0:
            break
        if i == 0:
            j -= 1
        elif j == 0:
            i -= 1
        else:
            a, b, c = acc[i - 1, j - 1], acc[i - 1, j], acc[i, j - 1]
            if a <= b and a <= c:
                i -= 1
                j -= 1
            elif b <= c:
                i -= 1
            else:
                j -= 1
    return acc[n - 1, m - 1], path[:k][::-1]


def align(user_xyz: np.ndarray, ref_xyz: np.ndarray, fps: float, method: str = "exact",
          window_frac: float = 0.15, min_window_s: float = 1.0, fastdtw_radius: int = 10) -> AlignmentResult:
    """Align learner to reference. Both are (T, 33, >=2) normalised poses at the same ``fps``."""
    fu, fr = pose_features(user_xyz), pose_features(ref_xyz)
    n, m = len(fu), len(fr)
    if n == 0 or m == 0:
        raise ValueError("empty sequence")
    nl = len(KEY_LANDMARKS)
    radius = int(max(np.ceil(window_frac * max(n, m)), np.ceil(min_window_s * fps), 1))
    lo, hi = band_mask_bounds(n, m, radius)
    if method == "exact":
        cost = cdist(fu, fr) / np.sqrt(nl)
        total, path = _dtw_band(np.ascontiguousarray(cost), lo, hi)
        total = float(total)
    elif method == "fastdtw":
        from fastdtw import fastdtw

        total, p = fastdtw(fu, fr, radius=fastdtw_radius, dist=lambda a, b: float(np.linalg.norm(a - b)))
        path = np.asarray(p, dtype=np.int64)
        total = float(total) / np.sqrt(nl)
    else:
        raise ValueError(f"unknown method {method!r}")
    path = np.asarray(path, dtype=np.int64)
    # learner frame -> mean matched reference index (rounded)
    sums = np.bincount(path[:, 0], weights=path[:, 1], minlength=n)
    cnts = np.bincount(path[:, 0], minlength=n)
    ref_index = np.clip(np.rint(sums / np.maximum(cnts, 1)), 0, m - 1).astype(int)
    diag = np.arange(n) * ((m - 1) / max(1, n - 1))
    lag = (diag - ref_index) / fps  # + when the learner shows a pose the reference showed earlier (late)
    abs_lag = (np.arange(n) - ref_index) / fps
    edge = (path[:, 1] == lo[path[:, 0]]) | (path[:, 1] == hi[path[:, 0]])
    edge &= ~((path[:, 1] == 0) | (path[:, 1] == m - 1))
    return AlignmentResult(path=path, distance=total, normalized_distance=total / len(path), ref_index=ref_index,
                           lag_s=lag, abs_lag_s=abs_lag, fps=fps, tempo_ratio=n / m, band_radius=radius,
                           band_hit_ratio=float(edge.mean()), method=method)
