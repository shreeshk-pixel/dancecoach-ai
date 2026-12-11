"""Mistake classifier: deterministic, explainable multi-label tagger (Phase 3D).

Inputs are numbers the pipeline already computed (no video, no learned weights):
  * signed joint-angle deviation d = learner - DTW-aligned reference (degrees, per frame),
  * the learner and aligned reference joint angles (for range-of-motion checks),
  * DTW local lag (s, + = learner late) and tempo ratio,
  * Rhythm arrays (beat times, learner velocity-peak times) and the Rhythm/Balance metric details,
  * the MIRRORED_SUSPECTED warning.

Each rule emits at most one item per code with:
  severity   "minor" | "moderate" | "major"  (from the size of the error vs the difficulty band)
  confidence 0..1 rule-evidence strength = 0.6 * min(1, flagged_fraction / 0.5) + 0.4 * min(1, excess / red_edge)
             (a deterministic strength of evidence, NOT a calibrated probability)
  count      number of separate episodes (runs >= MIN_RUN_S, gaps <= MERGE_GAP_S merged)
  episodes   up to 3 [start_s, end_s] windows on the learner time base
  evidence   the raw numbers that triggered the rule (so every tag is explainable)

All thresholds are PLACEHOLDER (synthetic calibration only, not validated against human ratings).
"""

from __future__ import annotations

import warnings as _warnings
from dataclasses import dataclass

import numpy as np

from .config import Band, Tolerance
from .preprocess import _runs
from .skeleton import JOINTS

MISTAKES_VERSION = "mk-1"

# PLACEHOLDER rule parameters
MIN_FLAGGED_FRACTION = 0.15   # share of valid frames that must meet a frame-level condition
MIN_RUN_S = 0.3               # an episode must last at least this long
MERGE_GAP_S = 0.2             # gaps shorter than this inside an episode are bridged
BENT_REF_KNEE_DEG = 160.0     # reference knee counts as "bent" below this angle
ROM_MIN_REF_DEG = 20.0        # reference knee range of motion needed for the stiffness rule
ROM_RATIO_STIFF = 0.5         # learner ROM below this share of the reference ROM = stiff
RHYTHM_FLAG_SCORE = 70.0      # rhythm score below this -> off-beat tag
TEMPO_RUSH_RATIO = 0.85       # learner clip shorter than 85 % of the reference -> rushing

LABELS = {
    "arm_under_extension": "Arms under-extended",
    "elbow_drop": "Dropped elbows / arms",
    "shallow_bend": "Shallow knee bend",
    "knee_stiffness": "Stiff knees",
    "torso_lean": "Torso lean",
    "hip_sway": "Hip sway",
    "timing_lag": "Behind the beat (lag)",
    "tempo_rush": "Rushing the tempo",
    "off_beat_rhythm": "Off-beat accents",
    "mirrored_orientation": "Mirrored orientation",
}
CATEGORY = {
    "arm_under_extension": "arms", "elbow_drop": "arms", "shallow_bend": "legs", "knee_stiffness": "legs",
    "torso_lean": "torso", "hip_sway": "torso", "timing_lag": "timing", "tempo_rush": "timing",
    "off_beat_rhythm": "rhythm", "mirrored_orientation": "orientation",
}
TIPS = {
    "arm_under_extension": "Reach further through the fingertips so the elbow opens to the reference line.",
    "elbow_drop": "Lift from the shoulder and keep the elbows at the reference height.",
    "shallow_bend": "Sink lower into the knees on the bending counts.",
    "knee_stiffness": "Keep the knees soft and let them bend and straighten with the movement.",
    "torso_lean": "Stack ribs over hips; avoid leaning further than the reference.",
    "hip_sway": "Engage your core so the hips only travel as much as the reference.",
    "timing_lag": "Anticipate each move and start it on the count.",
    "tempo_rush": "Wait for the count; let each move take its full time.",
    "off_beat_rhythm": "Count the music aloud and hit each accent exactly on the beat.",
    "mirrored_orientation": "You seem to be mirroring the reference; switch sides or tick 'mirror' on upload.",
}
SEV_RANK = {"major": 3, "moderate": 2, "minor": 1}
J = {n: i for i, n in enumerate(JOINTS)}


@dataclass
class _Flag:
    frac: float
    excess: float
    episodes: list[tuple[float, float]]


def _episodes(mask: np.ndarray, fps: float) -> list[tuple[float, float]]:
    gap, min_len = max(1, int(round(MERGE_GAP_S * fps))), max(1, int(round(MIN_RUN_S * fps)))
    merged: list[list[int]] = []
    for s, e in _runs(mask):
        if merged and s - merged[-1][1] <= gap:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return [(round(s / fps, 3), round(e / fps, 3)) for s, e in merged if e - s >= min_len]


def _flag(cond: np.ndarray, valid: np.ndarray, excess: np.ndarray, fps: float) -> _Flag | None:
    """Frame-level condition -> flag if enough valid frames meet it in at least one long-enough episode."""
    nv = int(valid.sum())
    if nv == 0:
        return None
    cond = cond & valid
    frac = float(cond.sum()) / nv
    eps = _episodes(cond, fps)
    if frac < MIN_FLAGGED_FRACTION or not eps:
        return None
    return _Flag(frac, float(np.mean(excess[cond])), eps)


def _confidence(frac: float, excess: float, scale: float) -> float:
    return round(float(np.clip(0.6 * min(1.0, frac / 0.5) + 0.4 * min(1.0, excess / max(scale, 1e-9)), 0.0, 1.0)), 3)


def _severity_deg(mean_abs_dev: float, band: Band) -> str:
    if mean_abs_dev > band.red:
        return "major"
    return "moderate" if mean_abs_dev > (band.yellow + band.red) / 2 else "minor"


def _item(code: str, severity: str, confidence: float, count: int, evidence: dict, joints: list[str] | None = None,
          episodes: list[tuple[float, float]] | None = None, frames_pct: float | None = None) -> dict:
    return {"code": code, "label": LABELS[code], "category": CATEGORY[code], "severity": severity,
            "confidence": confidence, "count": int(count), "joints": joints or [],
            "frames_pct": round(100 * frames_pct, 1) if frames_pct is not None else None,
            "episodes": [{"start_s": a, "end_s": b} for a, b in (episodes or [])[:3]],
            "evidence": evidence, "tip": TIPS[code]}


def _joint_rule(code: str, names: list[str], signed: np.ndarray, sign: int, band: Band, fps: float,
                extra_mask: dict[str, np.ndarray] | None = None) -> dict | None:
    """Generic rule: signed deviation beyond the yellow edge in direction ``sign`` (-1 = learner angle smaller)."""
    best: list[tuple[str, _Flag]] = []
    for n in names:
        d = signed[:, J[n]]
        valid = np.isfinite(d)
        dd = np.where(valid, d, 0.0) * sign
        cond = dd > band.yellow
        if extra_mask and n in extra_mask:
            cond &= extra_mask[n]
        f = _flag(cond, valid, dd, fps)
        if f:
            best.append((n, f))
    if not best:
        return None
    frac = max(f.frac for _, f in best)
    excess = max(f.excess for _, f in best)
    eps = sorted({e for _, f in best for e in f.episodes})
    return _item(code, _severity_deg(excess, band), _confidence(frac, excess - band.yellow, band.red), len(eps),
                 {"mean_signed_excess_deg": round(sign * excess, 2), "flagged_fraction": round(frac, 3),
                  "threshold_deg": band.yellow, "per_joint_fraction": {n: round(f.frac, 3) for n, f in best}},
                 [n for n, _ in best], eps, frac)


def _rom(a: np.ndarray) -> float:
    a = a[np.isfinite(a)]
    return float(np.percentile(a, 95) - np.percentile(a, 5)) if a.size >= 5 else float("nan")


def classify_mistakes(user_angles: np.ndarray, ref_angles_aligned: np.ndarray, lag_s: np.ndarray, tempo_ratio: float,
                      fps: float, band: Band, tol: Tolerance, metric_details: dict[str, dict | None],
                      metric_scores: dict[str, float | None], rhythm_arrays: dict | None = None,
                      warnings: dict[str, dict] | None = None) -> dict:
    """Return ``{"version", "items": [...], "counts_by_category", "note"}`` (items sorted worst first)."""
    ua = np.asarray(user_angles, dtype=np.float64)
    ra = np.asarray(ref_angles_aligned, dtype=np.float64)
    signed = ua - ra
    items: list[dict] = []

    # Arms
    r = _joint_rule("arm_under_extension", ["left_elbow", "right_elbow"], signed, -1, band, fps)
    if r:
        items.append(r)
    r = _joint_rule("elbow_drop", ["left_shoulder", "right_shoulder"], signed, -1, band, fps)
    if r:
        items.append(r)

    # Legs: shallow bend only where the reference really bends
    bent = {n: np.nan_to_num(ra[:, J[n]], nan=180.0) < BENT_REF_KNEE_DEG for n in ("left_knee", "right_knee")}
    r = _joint_rule("shallow_bend", ["left_knee", "right_knee"], signed, +1, band, fps, bent)
    if r:
        items.append(r)
    stiff = []
    for n in ("left_knee", "right_knee"):
        ru, rr = _rom(ua[:, J[n]]), _rom(ra[:, J[n]])
        if np.isfinite(ru) and np.isfinite(rr) and rr >= ROM_MIN_REF_DEG and ru < ROM_RATIO_STIFF * rr:
            stiff.append((n, ru, rr))
    if stiff:
        ratio = min(ru / rr for _, ru, rr in stiff)
        missing = max(rr - ru for _, ru, rr in stiff)
        sev = "major" if ratio < 0.25 else "moderate" if ratio < 0.4 else "minor"
        conf = round(float(np.clip(0.6 * (1 - ratio / ROM_RATIO_STIFF) + 0.4 * min(1.0, missing / (2 * band.red)), 0, 1)), 3)
        items.append(_item("knee_stiffness", sev, conf, len(stiff),
                           {"rom_ratio": round(ratio, 3), "per_joint_rom_deg": {n: {"learner": round(ru, 1),
                            "reference": round(rr, 1)} for n, ru, rr in stiff}, "threshold_ratio": ROM_RATIO_STIFF},
                           [n for n, _, _ in stiff]))

    # Torso lean (frames where |learner lean| exceeds |reference lean| by more than the yellow edge)
    sp_u, sp_r = ua[:, J["spine"]], ra[:, J["spine"]]
    valid = np.isfinite(sp_u) & np.isfinite(sp_r)
    with _warnings.catch_warnings():
        _warnings.simplefilter("ignore", RuntimeWarning)
        ex = np.where(valid, np.abs(sp_u) - np.abs(sp_r), 0.0)
    f = _flag(ex > band.yellow, valid, ex, fps)
    bal = metric_details.get("balance") or {}
    if f:
        items.append(_item("torso_lean", _severity_deg(f.excess, band), _confidence(f.frac, f.excess - band.yellow, band.red),
                           len(f.episodes), {"mean_excess_lean_deg": round(f.excess, 2), "flagged_fraction": round(f.frac, 3),
                                             "balance_torso_lean_deg": bal.get("torso_lean_deg"), "threshold_deg": band.yellow},
                           ["spine"], f.episodes, f.frac))

    # Hip sway (clip-level number from the Balance metric)
    sway = bal.get("hip_sway")
    if sway is not None and sway > tol.sway[0]:
        g, b = tol.sway
        sev = "major" if sway >= b else "moderate" if sway >= (g + b) / 2 else "minor"
        items.append(_item("hip_sway", sev, round(float(np.clip((sway - g) / (b - g), 0, 1)), 3), 1,
                           {"hip_sway_torso_units": sway, "good_edge": g, "bad_edge": b}, ["left_hip", "right_hip"]))

    # Timing (DTW local lag, + = learner late) and tempo
    lag = np.asarray(lag_s, dtype=np.float64)
    lv = np.isfinite(lag)
    good, bad = tol.lag_s
    for code, sign in (("timing_lag", 1), ("tempo_rush", -1)):
        sl = np.where(lv, lag, 0.0) * sign
        f = _flag(sl > good, lv, sl, fps)
        rushed = code == "tempo_rush" and tempo_ratio < TEMPO_RUSH_RATIO
        if f or rushed:
            frac = f.frac if f else 0.0
            excess = f.excess if f else 0.0
            if excess >= bad or (rushed and tempo_ratio < 0.7):
                sev = "major"
            else:
                sev = "moderate" if excess >= (good + bad) / 2 or rushed else "minor"
            conf = _confidence(frac, excess - good, bad - good)
            if rushed:
                conf = max(conf, round(float(np.clip((TEMPO_RUSH_RATIO - tempo_ratio) / 0.3 + 0.4, 0, 1)), 3))
            items.append(_item(code, sev, conf, len(f.episodes) if f else 1,
                               {"mean_lag_ms": round(sign * excess * 1000) if f else None, "flagged_fraction": round(frac, 3),
                                "lag_threshold_ms": round(good * 1000), "tempo_ratio": round(float(tempo_ratio), 3)},
                               [], f.episodes if f else [], frac if f else None))

    # Rhythm
    rs, rd = metric_scores.get("rhythm"), metric_details.get("rhythm") or {}
    if rs is not None and rs < RHYTHM_FLAG_SCORE:
        beats = np.asarray((rhythm_arrays or {}).get("beats_s", []), dtype=np.float64)
        peaks = np.asarray((rhythm_arrays or {}).get("peaks_s", []), dtype=np.float64)
        off = int(np.sum(np.min(np.abs(peaks[:, None] - beats[None, :]), axis=1) > tol.beat_tol_s)) \
            if peaks.size and beats.size else 0
        sev = "major" if rs < 40 else "moderate" if rs < 55 else "minor"
        conf = round(float(np.clip((RHYTHM_FLAG_SCORE - rs) / RHYTHM_FLAG_SCORE + 0.3, 0, 1)), 3)
        items.append(_item("off_beat_rhythm", sev, conf, max(off, 1),
                           {"rhythm_score": rs, "off_beat_peaks": off, "peaks": int(peaks.size),
                                         "beats": int(beats.size), "peak_precision": rd.get("peak_precision"),
                                         "beat_recall": rd.get("beat_recall"), "beat_source": rd.get("beat_source"),
                                         "threshold_score": RHYTHM_FLAG_SCORE}))

    # Orientation
    m = (warnings or {}).get("MIRRORED_SUSPECTED")
    if m is not None:
        gain = float(m.get("mirrored_score", 0) - m.get("score", 0))
        items.append(_item("mirrored_orientation", "major" if gain >= 30 else "moderate",
                           round(float(np.clip(gain / 30.0, 0.3, 1.0)), 3), 1,
                           {"score": m.get("score"), "mirrored_score": m.get("mirrored_score"), "gain": round(gain, 2)}))

    items.sort(key=lambda it: (-SEV_RANK[it["severity"]], -it["confidence"], it["code"]))
    counts: dict[str, int] = {}
    for it in items:
        counts[it["category"]] = counts.get(it["category"], 0) + 1
    return {"version": MISTAKES_VERSION, "items": items, "counts_by_category": counts,
            "note": "Rule-based tags from measured numbers; thresholds are PLACEHOLDER and confidence is rule-evidence "
                    "strength, not a calibrated probability."}
