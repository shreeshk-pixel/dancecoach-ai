"""Preprocessing: aspect correction, gap interpolation, normalisation, smoothing, resampling.

Order used by :func:`preprocess`:
1. aspect-correct x (MediaPipe x is divided by width, y by height),
2. mark low-visibility points missing and linearly interpolate gaps <= ``max_gap_s``,
3. centre each frame on the hip midpoint (landmarks 23, 24),
4. scale by the sequence-median torso length (hip midpoint -> shoulder midpoint 11, 12),
5. Savitzky-Golay smoothing on each contiguous valid run (window shrinks for short clips),
6. linear resampling to ``target_fps``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
from scipy.signal import savgol_filter

from .config import PreprocessConfig
from .pose_types import PoseSequence
from .skeleton import L_HIP, L_SHOULDER, LR_PAIRS, R_HIP, R_SHOULDER

log = logging.getLogger(__name__)


@dataclass
class NormalisedPose:
    """Preprocessed sequence: xyz (T, 33, 3) in torso units, valid mask (T, 33), at ``fps``."""

    xyz: np.ndarray
    valid: np.ndarray
    fps: float
    torso_scale: float
    hip_path: np.ndarray | None = None  # (T, 2) un-centred hip midpoint in torso units (for balance sway)

    @property
    def frame_count(self) -> int:
        """Number of frames."""
        return int(self.xyz.shape[0])

    @property
    def t_ms(self) -> np.ndarray:
        """Frame timestamps in milliseconds."""
        return np.arange(self.frame_count) * 1000.0 / self.fps


def aspect_correct(landmarks: np.ndarray, width: int, height: int) -> np.ndarray:
    """Return xyz with x multiplied by width/height so x and y share one unit (image heights)."""
    out = np.array(landmarks[..., :3], dtype=np.float64)
    out[..., 0] *= width / float(height)
    out[..., 2] *= width / float(height)  # MediaPipe z uses roughly the same scale as x
    return out


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Return [start, end) index pairs of consecutive True values."""
    runs, start = [], None
    for i, m in enumerate(mask):
        if m and start is None:
            start = i
        elif not m and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(mask)))
    return runs


def interpolate_gaps(xyz: np.ndarray, valid: np.ndarray, max_gap: int) -> tuple[np.ndarray, np.ndarray]:
    """Linearly interpolate interior gaps of at most ``max_gap`` frames, per landmark.

    Longer gaps and leading/trailing gaps stay NaN and invalid (flagged, not invented).
    """
    xyz = xyz.copy()
    valid = valid.copy()
    t = xyz.shape[0]
    idx = np.arange(t)
    for j in range(xyz.shape[1]):
        v = valid[:, j]
        if v.all() or not v.any():
            continue
        for s, e in _runs(~v):
            if s == 0 or e == t or (e - s) > max_gap:
                continue
            for k in range(xyz.shape[2]):
                xyz[s:e, j, k] = np.interp(idx[s:e], [s - 1, e], [xyz[s - 1, j, k], xyz[e, j, k]])
            valid[s:e, j] = True
    xyz[~valid] = np.nan
    return xyz, valid


def normalise(xyz: np.ndarray, valid: np.ndarray) -> tuple[np.ndarray, float]:
    """Centre each frame on the hip midpoint and divide by the median torso length.

    Returns (normalised xyz, torso scale). Raises ValueError if no frame has a usable torso.
    """
    torso_ok = valid[:, [L_HIP, R_HIP, L_SHOULDER, R_SHOULDER]].all(axis=1)
    if not torso_ok.any():
        raise ValueError("no frame has both hips and shoulders visible")
    hip_mid = (xyz[:, L_HIP] + xyz[:, R_HIP]) / 2.0
    sh_mid = (xyz[:, L_SHOULDER] + xyz[:, R_SHOULDER]) / 2.0
    torso = np.linalg.norm((sh_mid - hip_mid)[:, :2], axis=1)
    scale = float(np.median(torso[torso_ok]))
    if not np.isfinite(scale) or scale < 1e-6:
        raise ValueError("torso length is zero")
    # Frames where the hip midpoint is unknown: carry the nearest known centre.
    centre = hip_mid.copy()
    known = np.where(torso_ok)[0]
    for i in np.where(~torso_ok)[0]:
        centre[i] = hip_mid[known[np.argmin(np.abs(known - i))]]
    out = (xyz - centre[:, None, :]) / scale
    out[~valid] = np.nan
    return out, scale


def smooth(xyz: np.ndarray, valid: np.ndarray, window: int, polyorder: int) -> np.ndarray:
    """Savitzky-Golay smoothing along time on each contiguous valid run of each landmark.

    The window is reduced to the largest odd length that fits a run; runs too short for
    ``polyorder`` are left unsmoothed (short-clip fallback).
    """
    out = xyz.copy()
    for j in range(xyz.shape[1]):
        for s, e in _runs(valid[:, j]):
            n = e - s
            w = min(window, n if n % 2 == 1 else n - 1)
            if w <= polyorder or w < 3:
                continue
            out[s:e, j, :] = savgol_filter(xyz[s:e, j, :], w, polyorder, axis=0, mode="interp")
    return out


def resample(xyz: np.ndarray, valid: np.ndarray, src_fps: float, dst_fps: float) -> tuple[np.ndarray, np.ndarray]:
    """Linearly resample to ``dst_fps``; output length = floor(duration * dst_fps) (>= 1)."""
    t_src = xyz.shape[0]
    duration = t_src / src_fps
    n_dst = max(1, int(np.floor(duration * dst_fps + 1e-9)))
    src_t = np.arange(t_src) / src_fps
    dst_t = np.arange(n_dst) / dst_fps
    out = np.full((n_dst, xyz.shape[1], xyz.shape[2]), np.nan)
    vout = np.zeros((n_dst, xyz.shape[1]), dtype=bool)
    # validity: nearest source frame
    nearest = np.clip(np.rint(dst_t * src_fps).astype(int), 0, t_src - 1)
    for j in range(xyz.shape[1]):
        v = valid[:, j]
        if v.sum() < 1:
            continue
        for k in range(xyz.shape[2]):
            out[:, j, k] = np.interp(dst_t, src_t[v], xyz[v, j, k])
        vout[:, j] = v[nearest]
    out[~vout] = np.nan
    return out, vout


def mirror_lr(xyz: np.ndarray, valid: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray | None]:
    """Mirror a normalised pose: negate x and swap left/right landmark indices."""
    out = xyz.copy()
    out[..., 0] = -out[..., 0]
    vout = None if valid is None else valid.copy()
    for a, b in LR_PAIRS:
        out[:, [a, b]] = out[:, [b, a]]
        if vout is not None:
            vout[:, [a, b]] = vout[:, [b, a]]
    return out, vout


def preprocess(seq: PoseSequence, cfg: PreprocessConfig | None = None) -> NormalisedPose:
    """Run the full preprocessing chain on a raw :class:`PoseSequence`."""
    cfg = cfg or PreprocessConfig()
    if seq.frame_count == 0:
        raise ValueError("empty pose sequence")
    xyz = aspect_correct(seq.landmarks, seq.width, seq.height)
    vis = seq.landmarks[..., 3]
    valid = np.isfinite(xyz).all(axis=2) & (np.nan_to_num(vis, nan=0.0) >= cfg.visibility_threshold)
    xyz[~valid] = np.nan
    max_gap = max(1, int(round(cfg.max_gap_s * seq.fps)))
    xyz, valid = interpolate_gaps(xyz, valid, max_gap)
    hip = ((xyz[:, L_HIP] + xyz[:, R_HIP]) / 2.0)[:, None, :]
    hip_ok = valid[:, [L_HIP, R_HIP]].all(axis=1)[:, None]
    xyz, scale = normalise(xyz, valid)
    hip = smooth(hip / scale, hip_ok, cfg.savgol_window, cfg.savgol_polyorder)
    xyz = smooth(xyz, valid, cfg.savgol_window, cfg.savgol_polyorder)
    xyz, valid = resample(xyz, valid, seq.fps, cfg.target_fps)
    hip, _ = resample(hip, hip_ok, seq.fps, cfg.target_fps) if hip_ok.any() else (np.full((len(xyz), 1, 3), np.nan), None)
    log.debug("preprocessed", extra={"frames": int(xyz.shape[0]), "torso_scale": scale})
    return NormalisedPose(xyz=xyz, valid=valid, fps=cfg.target_fps, torso_scale=scale, hip_path=hip[:, 0, :2])
