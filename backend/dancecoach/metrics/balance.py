"""Balance metric: hip sway, torso lean and standing-foot stability, relative to the reference.

On DTW-aligned frames (all lengths in torso units, after hip-centring/torso scaling):
  e_sway = RMS_i[(hx_u(i) - mean hx_u) - (hx_r(j(i)) - mean hx_r)]   lateral hip-path deviation
  e_lean = mean_i max(0, |lean_u(i)| - |lean_r(j(i))|)               excess torso lean vs vertical (deg)
  e_foot = max(0, v_u - v_r)   v = median speed of the standing (lower) ankle in absolute coordinates
  Balance = 100 * (0.4 ramp(e_sway) + 0.3 ramp(e_lean) + 0.3 ramp(e_foot))   in [0, 100]
Intentional sway/lean present in the reference is therefore not penalised.
"""

from __future__ import annotations

import numpy as np

from ..aligner import AlignmentResult
from ..config import Tolerance, ramp
from ..preprocess import NormalisedPose
from ..skeleton import L_ANKLE, L_HIP, L_SHOULDER, R_ANKLE, R_HIP, R_SHOULDER, spine_lean
from .overall import MetricResult


def _lean(xyz: np.ndarray) -> np.ndarray:
    return spine_lean((xyz[:, L_SHOULDER] + xyz[:, R_SHOULDER]) / 2, (xyz[:, L_HIP] + xyz[:, R_HIP]) / 2)


def _stance_speed(p: NormalisedPose) -> float:
    hip = p.hip_path if p.hip_path is not None else np.zeros((p.frame_count, 2))
    la, ra = p.xyz[:, L_ANKLE, :2] + hip, p.xyz[:, R_ANKLE, :2] + hip
    stance = np.where((np.nan_to_num(la[:, 1], nan=-9) >= np.nan_to_num(ra[:, 1], nan=-9))[:, None], la, ra)
    if len(stance) < 2:
        return 0.0
    sp = np.linalg.norm(np.diff(stance, axis=0), axis=1) * p.fps
    sp = sp[np.isfinite(sp)]
    return float(np.median(sp)) if sp.size else float("nan")


def balance_score(user: NormalisedPose, ref: NormalisedPose, al: AlignmentResult, tol: Tolerance) -> MetricResult:
    j = al.ref_index
    hu = user.hip_path[:, 0] if user.hip_path is not None else np.zeros(user.frame_count)
    hr = (ref.hip_path[:, 0] if ref.hip_path is not None else np.zeros(ref.frame_count))[j]
    d = (hu - np.nanmean(hu)) - (hr - np.nanmean(hr))
    d = d[np.isfinite(d)]
    lu, lr = _lean(user.xyz), _lean(ref.xyz)[j]
    ex = np.maximum(0.0, np.abs(lu) - np.abs(lr))
    ex = ex[np.isfinite(ex)]
    if d.size == 0 and ex.size == 0:
        return MetricResult("balance", None, False, "INSUFFICIENT_LANDMARKS")
    e_sway = float(np.sqrt(np.mean(d ** 2))) if d.size else 0.0
    e_lean = float(np.mean(ex)) if ex.size else 0.0
    vu, vr = _stance_speed(user), _stance_speed(ref)
    e_foot = max(0.0, vu - vr) if np.isfinite(vu) and np.isfinite(vr) else 0.0
    s1, s2, s3 = float(ramp(e_sway, *tol.sway)), float(ramp(e_lean, *tol.lean_deg)), float(ramp(e_foot, *tol.foot_speed))
    score = float(np.clip(100 * (0.4 * s1 + 0.3 * s2 + 0.3 * s3), 0, 100))
    return MetricResult("balance", round(score, 2), True, detail={
        "hip_sway": round(e_sway, 4), "torso_lean_deg": round(e_lean, 2), "foot_instability": round(e_foot, 4),
        "learner_mean_abs_lean_deg": round(float(np.nanmean(np.abs(lu))), 2) if np.isfinite(lu).any() else None,
        "sway_component": round(100 * s1, 2), "lean_component": round(100 * s2, 2), "foot_component": round(100 * s3, 2)})
