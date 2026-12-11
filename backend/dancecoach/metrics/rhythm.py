"""Rhythm metric: learner movement-velocity peaks vs music beats.

Movement speed s(t) = sum over the 12 key landmarks of |velocity| (torso units / s), computed on
the absolute (hip path added back) learner pose and lightly smoothed. Peaks are found with
``scipy.signal.find_peaks`` (min spacing 0.5 beat period, prominence >= 10 % of the speed range).

Beats come from librosa (uploaded music, else the video's audio). Fallback when there is no
usable audio: a regular grid at the reference routine's BPM whose phase is chosen to best fit
the learner's peaks (so it measures a steady pulse at the right tempo, not alignment to the
actual song; flagged in ``detail.beat_source = "reference_bpm"``). No audio and no BPM ->
metric unavailable (reason ``NO_MUSIC``) and its weight is redistributed.

  h(peak) = max(0, 1 - |peak - nearest beat| / tol)        tol = difficulty beat tolerance (s)
  P = mean h over peaks     R = fraction of beats with a peak within tol
  raw(x) = 100 * (0.6 P + 0.4 R) for sequence x
  Rhythm = min(100, 100 * raw(learner) / raw(reference))  if raw(reference) >= 20, else raw(learner)
The reference's own peaks are scored against a grid at the routine BPM (phase fitted to the
reference), so the professional's accents define "on the beat" for that routine and a perfect
copy of the reference scores 100 even if our peak detector does not land every accent on a beat.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import find_peaks, savgol_filter

from ..aligner import KEY_LANDMARKS
from ..audio import BeatInfo, beat_grid
from ..config import Tolerance
from ..preprocess import NormalisedPose
from .overall import MetricResult


def movement_speed(p: NormalisedPose) -> np.ndarray:
    hip = p.hip_path if p.hip_path is not None else np.zeros((p.frame_count, 2))
    a = p.xyz[:, KEY_LANDMARKS, :2] + np.nan_to_num(hip)[:, None, :]
    v = np.linalg.norm(np.diff(a, axis=0), axis=-1) * p.fps
    s = np.nansum(np.where(np.isfinite(v), v, 0.0), axis=1)
    s = np.concatenate([[s[0] if s.size else 0.0], s])
    if s.size >= 5:
        s = savgol_filter(s, 5, 2)
    return s


def velocity_peaks(p: NormalisedPose, period_s: float) -> np.ndarray:
    s = movement_speed(p)
    if s.size < 3 or np.ptp(s) < 1e-6:
        return np.array([])
    idx, _ = find_peaks(s, distance=max(1, int(0.5 * period_s * p.fps)), prominence=0.1 * float(np.ptp(s)))
    return idx / p.fps


def _score(peaks: np.ndarray, beats: np.ndarray, tol: float) -> tuple[float, float, float]:
    if peaks.size == 0 or beats.size == 0:
        return 0.0, 0.0, 0.0
    d_peak = np.min(np.abs(peaks[:, None] - beats[None, :]), axis=1)
    p = float(np.mean(np.maximum(0.0, 1 - d_peak / tol)))
    d_beat = np.min(np.abs(beats[:, None] - peaks[None, :]), axis=1)
    r = float(np.mean(d_beat <= tol))
    return 100 * (0.6 * p + 0.4 * r), p, r


def _grid_fit(peaks: np.ndarray, bpm: float, duration: float, tol: float):
    best = (-1.0, 0.0, 0.0, np.array([]))
    period = 60.0 / bpm
    for ph in np.linspace(0, period, 24, endpoint=False):
        g = beat_grid(bpm, duration, ph)
        sc, p_, r_ = _score(peaks, g, tol)
        if sc > best[0]:
            best = (sc, p_, r_, g)
    return best


def rhythm_score(user: NormalisedPose, beats: BeatInfo | None, ref_bpm: float | None, tol: Tolerance,
                 reason_if_missing: str = "NO_MUSIC", ref: NormalisedPose | None = None) -> tuple[MetricResult, dict]:
    """Return (metric, arrays for analysis.json: beats_s, peaks_s)."""
    duration = user.frame_count / user.fps
    if beats is None and not ref_bpm:
        return MetricResult("rhythm", None, False, reason_if_missing,
                            detail={"note": "No music track and no reference BPM; rhythm skipped and its weight redistributed."}), {"beats_s": [], "peaks_s": []}  # noqa: E501
    if beats is not None:
        period = 60.0 / beats.bpm if beats.bpm else float(np.median(np.diff(beats.beats_s)))
        peaks = velocity_peaks(user, period)
        b = beats.beats_s[(beats.beats_s >= 0) & (beats.beats_s <= duration)]
        score, p, r = _score(peaks, b, tol.beat_tol_s)
        src, bpm = beats.source, beats.bpm
    else:
        period = 60.0 / float(ref_bpm)
        peaks = velocity_peaks(user, period)
        score, p, r, b = _grid_fit(peaks, float(ref_bpm), duration, tol.beat_tol_s)  # phase fitted to learner
        src, bpm = "reference_bpm", float(ref_bpm)
    raw = float(score)
    ref_raw = None
    rb = ref_bpm or bpm
    if ref is not None and rb:
        rpk = velocity_peaks(ref, 60.0 / rb)
        ref_raw = _grid_fit(rpk, float(rb), ref.frame_count / ref.fps, tol.beat_tol_s)[0]
        if ref_raw >= 20:
            score = 100.0 * raw / ref_raw
    score = float(np.clip(score, 0, 100))
    detail = {"beat_source": src, "bpm": round(bpm, 1) if bpm else None, "beats": int(len(b)), "peaks": int(len(peaks)),
              "peak_precision": round(p, 4), "beat_recall": round(r, 4), "tolerance_s": tol.beat_tol_s,
              "learner_raw": round(raw, 2), "reference_raw": round(ref_raw, 2) if ref_raw is not None else None}
    if src == "reference_bpm":
        detail["note"] = (f"No usable music in your upload; compared with a steady {bpm:.0f} BPM grid from the "
                          "reference routine (approximate: checks a steady pulse at the right tempo).")
    return MetricResult("rhythm", round(score, 2), True, detail=detail), {
        "beats_s": [round(float(x), 3) for x in b], "peaks_s": [round(float(x), 3) for x in peaks]}
