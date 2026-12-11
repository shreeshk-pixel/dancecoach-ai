"""Problem-moments timeline: top timestamped windows where the learner deviates most.

Candidates (all on the learner time base, after DTW alignment):
  * posture: per joint, runs of frames with |angle deviation| > yellow edge (gaps <= 0.2 s merged,
    runs >= 0.3 s kept); importance = sum of deviation over the run; severity "major" if the peak
    exceeds the red edge else "minor".
  * synchronization: runs with |local lag| > lag_good (>= 0.5 s long); importance = sum |lag| * 30.
Top ``max_items`` by importance are returned, ranked 1..N by importance.
"""

from __future__ import annotations

import numpy as np

from .config import Band, Tolerance
from .preprocess import _runs
from .skeleton import JOINTS


def _merge(mask: np.ndarray, gap: int) -> list[tuple[int, int]]:
    runs = _runs(mask)
    out: list[list[int]] = []
    for s, e in runs:
        if out and s - out[-1][1] <= gap:
            out[-1][1] = e
        else:
            out.append([s, e])
    return [(s, e) for s, e in out]


def _fmt(t: float) -> str:
    return f"{int(t // 60)}:{int(t % 60):02d}"


def describe(joint: str, signed: float, t: float) -> str:
    """Template sentence (the 3C feedback engine builds on this)."""
    a = abs(signed)
    pretty = joint.replace("_", " ")
    if joint == "spine":
        side = "image-right" if signed > 0 else "image-left"
        return f"Your torso leans about {a:.0f}° more to the {side} than the reference at {_fmt(t)}."
    if joint.endswith(("elbow", "knee")):
        how = "more bent" if signed < 0 else "straighter"
    elif joint.endswith("shoulder"):
        how = "raised higher" if signed > 0 else "held lower"
    else:
        how = "more open" if signed > 0 else "more flexed"
    return f"Your {pretty} is about {a:.0f}° {how} than the reference at {_fmt(t)}."


def problem_moments(signed_dev: np.ndarray, lag_s: np.ndarray, ref_index: np.ndarray, fps: float, band: Band,
                    tol: Tolerance, max_items: int = 8) -> list[dict]:
    """Top ``max_items`` unmerged problem windows (3B behaviour; 3C feedback merges candidates)."""
    cands = problem_candidates(signed_dev, lag_s, fps, band, tol)
    return _to_items(cands, ref_index, fps, max_items)


def problem_candidates(signed_dev: np.ndarray, lag_s: np.ndarray, fps: float, band: Band, tol: Tolerance) -> list[dict]:
    """All raw candidate windows (frame indices start/end/peak, importance) before ranking."""
    cands: list[dict] = []
    gap, min_len = int(round(0.2 * fps)), max(1, int(round(0.3 * fps)))
    absdev = np.abs(signed_dev)
    for j, name in enumerate(JOINTS[: signed_dev.shape[1]]):
        d = absdev[:, j]
        for s, e in _merge(np.nan_to_num(d, nan=0.0) > band.yellow, gap):
            if e - s < min_len:
                continue
            seg = np.nan_to_num(d[s:e], nan=0.0)
            k = s + int(np.argmax(seg))
            peak = float(d[k])
            cands.append({"metric": "posture", "joint": name, "start": s, "end": e, "peak": k,
                          "importance": float(seg.sum()), "error_deg": round(float(signed_dev[k, j]), 1),
                          "severity": "major" if peak > band.red else "minor",
                          "text": describe(name, float(signed_dev[k, j]), k / fps)})
    for s, e in _merge(np.abs(lag_s) > tol.lag_s[0], gap):
        if e - s < max(1, int(round(0.5 * fps))):
            continue
        seg = np.abs(lag_s[s:e])
        k = s + int(np.argmax(seg))
        lag = float(lag_s[k])
        cands.append({"metric": "synchronization", "joint": None, "start": s, "end": e, "peak": k,
                      "importance": float(seg.sum() * 30), "error_deg": None, "lag_ms": round(lag * 1000),
                      "severity": "major" if abs(lag) > tol.lag_s[1] else "minor",
                      "text": f"You are about {abs(lag):.1f} s {'behind' if lag > 0 else 'ahead of'} the reference around {_fmt(k / fps)}."})  # noqa: E501
    return cands


def _to_items(cands: list[dict], ref_index: np.ndarray, fps: float, max_items: int) -> list[dict]:
    cands = sorted(cands, key=lambda c: -c["importance"])
    out = []
    for rank, c in enumerate(cands[:max_items], start=1):
        out.append({"id": rank, "rank": rank, "kind": "issue", "metric": c["metric"], "joint": c["joint"],
                    "worst_joint": c["joint"], "severity": c["severity"],
                    "start_s": round(c["start"] / fps, 3), "end_s": round(c["end"] / fps, 3),
                    "peak_s": round(c["peak"] / fps, 3), "ref_peak_s": round(float(ref_index[c["peak"]]) / fps, 3),
                    "error_deg": c["error_deg"], "lag_ms": c.get("lag_ms"), "text": c["text"]})
    return out
