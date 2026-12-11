"""Body-movement metric: cosine similarity of pose vectors and limb trajectories.

On DTW-aligned frame pairs (learner frame i, reference frame j(i)):
  * pose vector p = concatenation of the 8 unit limb-direction vectors (upper arms, forearms,
    thighs, shins); pose cosine c_p(i) = <p_u, p_r> / (|p_u||p_r|) (= mean limb cosine).
  * trajectory vector v = displacement of the 12 key landmarks over k = round(0.2 s * fps) frames;
    c_v(i) = cosine(v_u, v_r); if both are still (|v| < eps) c_v = 1, if only one moves c_v = 0.
  P = mean_i ramp01(c_p, floor_p),  V = mean_i ramp01(c_v, floor_v),  ramp01(c, f) = clip((c-f)/(1-f), 0, 1)
  Body movement = 100 * (0.5 P + 0.5 V)            in [0, 100] by construction
"""

from __future__ import annotations

import warnings

import numpy as np

from ..aligner import KEY_LANDMARKS, AlignmentResult
from ..config import Tolerance
from .overall import MetricResult

LIMBS = [(11, 13), (13, 15), (12, 14), (14, 16), (23, 25), (25, 27), (24, 26), (26, 28)]
STILL_EPS = 0.02  # torso units per window, PLACEHOLDER


def _unit_limbs(xyz: np.ndarray) -> np.ndarray:
    v = np.stack([xyz[:, b, :2] - xyz[:, a, :2] for a, b in LIMBS], axis=1)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        return v / np.where(n > 1e-9, n, np.nan)


def _ramp01(c: np.ndarray, floor: float) -> np.ndarray:
    return np.clip((c - floor) / (1.0 - floor), 0.0, 1.0)


def body_movement_score(user_xyz: np.ndarray, ref_xyz: np.ndarray, al: AlignmentResult, tol: Tolerance) -> MetricResult:
    r = al.aligned(ref_xyz)
    lu, lr = _unit_limbs(user_xyz), _unit_limbs(r)
    limb_cos = np.sum(lu * lr, axis=-1)  # (N, 8)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)
        pose_cos = np.nanmean(np.where(np.isfinite(limb_cos), limb_cos, np.nan), axis=1) if limb_cos.size else np.array([])
    pose_cos = pose_cos[np.isfinite(pose_cos)]
    if pose_cos.size == 0:
        return MetricResult("body_movement", None, False, "INSUFFICIENT_LANDMARKS")
    k = max(1, int(round(0.2 * al.fps)))
    fu = np.nan_to_num(user_xyz[:, KEY_LANDMARKS, :2]).reshape(len(user_xyz), -1)
    fr = np.nan_to_num(r[:, KEY_LANDMARKS, :2]).reshape(len(r), -1)
    if len(fu) > k:
        vu, vr = fu[k:] - fu[:-k], fr[k:] - fr[:-k]
        nu, nr = np.linalg.norm(vu, axis=1), np.linalg.norm(vr, axis=1)
        mu, mr = nu > STILL_EPS, nr > STILL_EPS
        with np.errstate(invalid="ignore", divide="ignore"):
            c = np.sum(vu * vr, axis=1) / (nu * nr)
        vel_cos = np.where(mu & mr, c, np.where(~mu & ~mr, 1.0, 0.0))
    else:
        vel_cos = np.ones(1)
    p = float(np.mean(_ramp01(pose_cos, tol.pose_cos_floor)))
    v = float(np.mean(_ramp01(vel_cos, tol.vel_cos_floor)))
    score = float(np.clip(100 * (0.5 * p + 0.5 * v), 0, 100))
    return MetricResult("body_movement", round(score, 2), True, detail={
        "pose_cosine": round(float(np.mean(pose_cos)), 4), "limb_path_cosine": round(float(np.mean(vel_cos)), 4),
        "pose_component": round(100 * p, 2), "trajectory_component": round(100 * v, 2)})
