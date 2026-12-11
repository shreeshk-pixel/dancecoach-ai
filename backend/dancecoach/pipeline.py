"""Pipeline orchestration (pure: no web or database code).

Stages and progress ranges reported through ``progress(stage, pct)``:
validating 0-10, pose_extraction 10-70, preprocessing 70-72, alignment (audio + DTW) 72-76,
metrics 76-82, rendering (side-by-side + ghost overlay) 82-99.
"""

from __future__ import annotations

import warnings as _warnings

import ctypes
import gc
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import SCORING_VERSION
from .config import Difficulty, PreprocessConfig, ScoringConfig
from .errors import PipelineError
from .aligner import AlignmentResult, align
from .audio import BeatInfo, load_beats
from .metrics import MetricResult, overall_score, posture_score
from .metrics.balance import balance_score
from .metrics.body_movement import body_movement_score
from .metrics.rhythm import rhythm_score
from .metrics.synchronization import synchronization_score
from .feedback import generate_feedback
from .ml.style_form_model import compute_ai_insights
from .mistakes import classify_mistakes
from .timeline import problem_candidates
from .pose_types import PoseSequence
from .preprocess import NormalisedPose, mirror_lr, preprocess
from .skeleton import JOINTS, L_ANKLE, L_KNEE, R_ANKLE, R_KNEE, joint_angles
from .validation import probe, validate_light_and_person
from .visualize.renderer import render_ghost_overlay, render_side_by_side

log = logging.getLogger(__name__)


def release_native_memory(extractor: object, method: str) -> None:
    """Close one MediaPipe landmarker early and return freed heap pages to the OS.

    Low-memory hosts (e.g. a 512 MB container) otherwise keep both landmarkers loaded for the
    whole job and can run out of memory in later stages. The landmarker is re-created lazily
    if the extractor is used again. Safe with test doubles that lack these methods.
    """
    fn = getattr(extractor, method, None)
    if callable(fn):
        fn()
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)  # glibc only; no-op elsewhere
    except (OSError, AttributeError):
        pass

ProgressFn = Callable[[str, int], None]


@dataclass
class PipelineSettings:
    """Runtime knobs passed in by the app layer (all PLACEHOLDER thresholds)."""

    preprocess: PreprocessConfig = field(default_factory=PreprocessConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    min_detect_ratio: float = 0.5
    low_light_fail_luma: float = 40.0
    low_light_warn_luma: float = 60.0
    validation_sample_frames: int = 30
    low_detection_warn_ratio: float = 0.8
    mirror_warn_margin: float = 15.0
    ffmpeg_path: str | None = None


@dataclass
class AnalysisOutput:
    """Everything the app layer persists for one session."""

    metrics: list[MetricResult]
    overall: float
    joint_stats: dict[str, dict]
    warnings: dict[str, dict]
    video_duration_s: float | None
    media: dict
    timings_s: dict[str, float]
    scoring_version: str = SCORING_VERSION
    timeline: list[dict] = field(default_factory=list)
    coaching: dict | None = None
    mistakes: dict | None = None
    ai_insights: dict | None = None


def _noop(stage: str, pct: int) -> None:
    pass


@dataclass
class Comparison:
    """All scores for one learner/reference pair (pose-level, no video I/O)."""

    posture: object
    metrics: list[MetricResult]
    overall: float
    alignment: AlignmentResult
    ref_xyz: np.ndarray
    ref_valid: np.ndarray
    signed_dev: np.ndarray
    timeline: list[dict]
    rhythm_arrays: dict
    warnings: dict[str, dict]
    coaching: dict | None = None
    mistakes: dict | None = None


def compare_poses(user: NormalisedPose, ref: NormalisedPose, difficulty: Difficulty, scoring: ScoringConfig,
                  mirror_warn_margin: float = 15.0, beats: BeatInfo | None = None, ref_bpm: float | None = None,
                  audio_warnings: list[str] | None = None) -> Comparison:
    """DTW-align the learner to the reference and compute all five metrics plus the overall score."""
    band, tol = scoring.bands[difficulty], scoring.tolerances[difficulty]
    al = align(user.xyz, ref.xyz, user.fps, scoring.dtw_method, scoring.dtw_window_frac, scoring.dtw_min_window_s)
    ua = joint_angles(user.xyz, user.valid)
    ra = joint_angles(ref.xyz, ref.valid)
    ra_al = al.aligned(ra)
    pr = posture_score(ua, ra_al, band, scoring.min_valid_fraction)
    warnings: dict[str, dict] = {}
    for w in audio_warnings or []:
        warnings[w] = {}
    if not pr.available:
        return Comparison(pr, [], 0.0, al, al.aligned(ref.xyz), al.aligned(ref.valid), ua - ra_al, [], {}, warnings)
    sync = synchronization_score(al, tol)
    body = body_movement_score(user.xyz, ref.xyz, al, tol)
    bal = balance_score(user, ref, al, tol)
    rhy, rarr = rhythm_score(user, beats, ref_bpm, tol, "MUSIC_UNREADABLE" if "MUSIC_UNREADABLE" in warnings else "NO_MUSIC", ref)
    posture = MetricResult("posture", pr.score, True, detail={"by_joint_group_deg": pr.by_group(),
                                                              "valid_fraction": round(pr.valid_fraction, 3)})
    overall, metrics = overall_score([posture, sync, body, rhy, bal], scoring.weights)
    # Mirror check: does the mirrored learner match clearly better (posture + sync)?
    mx, mv = mirror_lr(user.xyz, user.valid)
    mal = align(mx, ref.xyz, user.fps, scoring.dtw_method, scoring.dtw_window_frac, scoring.dtw_min_window_s)
    mpr = posture_score(joint_angles(mx, mv), mal.aligned(ra), band, scoring.min_valid_fraction)
    if mpr.available:
        msync = synchronization_score(mal, tol)
        a, b = (pr.score + sync.score) / 2, (mpr.score + msync.score) / 2
        if b - a >= mirror_warn_margin:
            warnings["MIRRORED_SUSPECTED"] = {"score": round(a, 2), "mirrored_score": round(b, 2)}
    ratio = user.frame_count / max(1, ref.frame_count)
    if ratio < 0.5 or ratio > 2.0:
        warnings["LENGTH_RATIO_EXTREME"] = {"learner_to_reference_ratio": round(ratio, 3)}
    if abs(al.tempo_ratio - 1) > 0.15:
        warnings["TEMPO_MISMATCH"] = {"tempo_ratio": round(al.tempo_ratio, 3)}
    cands = problem_candidates(ua - ra_al, al.lag_s, user.fps, band, tol)
    coaching = generate_feedback([{"key": m.key, "score": m.score, "available": m.available} for m in metrics], overall,
                                 {k: v.__dict__ for k, v in pr.joint_stats.items()}, cands, user.fps, band,
                                 difficulty.value, al.ref_index, scoring.max_problem_moments)
    tl = coaching["issues"]  # merged + ranked problem moments double as the timeline
    mistakes = classify_mistakes(ua, ra_al, al.lag_s, al.tempo_ratio, user.fps, band, tol,
                                 {m.key: m.detail for m in metrics}, {m.key: (m.score if m.available else None) for m in metrics},
                                 rarr, warnings)
    return Comparison(pr, metrics, overall, al, al.aligned(ref.xyz), al.aligned(ref.valid), ua - ra_al, tl, rarr, warnings,
                      coaching, mistakes)


def analyse_poses(user_seq: PoseSequence, ref_seq: PoseSequence, difficulty: Difficulty = Difficulty.INTERMEDIATE,
                  settings: PipelineSettings | None = None, mirror: bool = False, beats: BeatInfo | None = None,
                  ref_bpm: float | None = None, full: bool = False):
    """Pose-level analysis (no video I/O).

    Returns (posture_result, overall, metrics, warnings), or the full :class:`Comparison` if ``full``.
    """
    s = settings or PipelineSettings()
    user = preprocess(user_seq, s.preprocess)
    ref = preprocess(ref_seq, s.preprocess)
    if mirror:
        user.xyz, user.valid = mirror_lr(user.xyz, user.valid)
        if user.hip_path is not None:
            user.hip_path = user.hip_path * np.array([-1.0, 1.0])
    c = compare_poses(user, ref, difficulty, s.scoring, s.mirror_warn_margin, beats, ref_bpm)
    if not c.posture.available:
        raise PipelineError("NO_PERSON_DETECTED", {"reason": "insufficient_landmarks",
                                                   "valid_fraction": round(c.posture.valid_fraction, 3)}, "metrics")
    return c if full else (c.posture, c.overall, c.metrics, c.warnings)


def run_analysis(video_path: Path, ref_seq: PoseSequence, results_dir: Path, difficulty: Difficulty,
                 extractor, settings: PipelineSettings | None = None, mirror: bool = False,
                 progress: ProgressFn = _noop, music_path: Path | None = None,
                 ref_bpm: float | None = None) -> AnalysisOutput:
    """Full video analysis: validate -> extract -> preprocess -> score -> render.

    Args:
        video_path: learner video (temporary; caller deletes it).
        ref_seq: reference PoseSequence (pre-extracted at ingest time).
        results_dir: where ``side_by_side.mp4`` and ``analysis.json`` are written.
        difficulty: difficulty mode.
        extractor: object with ``detect_people(frames) -> list[bool]`` and
            ``extract(path, progress) -> PoseSequence`` (MediaPipe or a test double).
    """
    s = settings or PipelineSettings()
    timings: dict[str, float] = {}
    warnings: dict[str, dict] = {}

    t = time.perf_counter()
    progress("validating", 2)
    pr0 = probe(video_path)
    try:
        dec = validate_light_and_person(video_path, extractor.detect_people, s.validation_sample_frames,
                                        s.min_detect_ratio, s.low_light_fail_luma, s.low_light_warn_luma)
    finally:
        release_native_memory(extractor, "release_image")
    for w in dec.warnings:
        warnings[w] = {"median_brightness": dec.details["median_brightness"]}
    timings["validating"] = time.perf_counter() - t

    t = time.perf_counter()
    progress("pose_extraction", 10)
    try:
        seq = extractor.extract(video_path, lambda f: progress("pose_extraction", 10 + int(60 * f)))
    finally:
        release_native_memory(extractor, "release_video")
    timings["pose_extraction"] = time.perf_counter() - t
    if seq.detected_ratio < s.min_detect_ratio:
        raise PipelineError("NO_PERSON_DETECTED", {"detected_ratio": round(seq.detected_ratio, 3),
                                                   "min_required_ratio": s.min_detect_ratio}, "pose_extraction")
    if seq.detected_ratio < s.low_detection_warn_ratio:
        warnings["LOW_DETECTION_RATE"] = {"detected_ratio": round(seq.detected_ratio, 3)}

    # Optional AIST++-trained style / pro-form insights (numbers only; never raises, None if clip too short).
    t = time.perf_counter()
    ai_insights = compute_ai_insights(seq.landmarks, seq.fps, seq.width, seq.height)
    timings["ai_insights"] = time.perf_counter() - t

    t = time.perf_counter()
    progress("preprocessing", 70)
    try:
        user = preprocess(seq, s.preprocess)
        ref = preprocess(ref_seq, s.preprocess)
    except ValueError as exc:
        raise PipelineError("NO_PERSON_DETECTED", {"reason": str(exc)}, "preprocessing") from exc
    if mirror:
        user.xyz, user.valid = mirror_lr(user.xyz, user.valid)
        if user.hip_path is not None:
            user.hip_path = user.hip_path * np.array([-1.0, 1.0])
    lower = user.valid[:, [L_KNEE, R_KNEE, L_ANKLE, R_ANKLE]].mean()
    if lower < 0.5:
        warnings["PARTIAL_BODY"] = {"lower_body_visible_ratio": round(float(lower), 3)}
    timings["preprocessing"] = time.perf_counter() - t

    t = time.perf_counter()
    progress("alignment", 72)
    beats, audio_warns = load_beats(music_path, video_path, s.ffmpeg_path)
    timings["audio"] = time.perf_counter() - t
    t = time.perf_counter()
    progress("metrics", 76)
    c = compare_poses(user, ref, difficulty, s.scoring, s.mirror_warn_margin, beats, ref_bpm, audio_warns)
    warnings.update(c.warnings)
    pr = c.posture
    if not pr.available:
        raise PipelineError("NO_PERSON_DETECTED", {"reason": "insufficient_landmarks",
                                                   "valid_fraction": round(pr.valid_fraction, 3)}, "metrics")
    timings["alignment_and_metrics"] = time.perf_counter() - t

    t = time.perf_counter()
    progress("rendering", 82)
    results_dir.mkdir(parents=True, exist_ok=True)
    media = {"side_by_side": render_side_by_side(results_dir / "side_by_side.mp4", user.xyz, user.valid, c.ref_xyz,
                                                 c.ref_valid, pr.severity, user.fps, s.ffmpeg_path)}
    progress("rendering", 90)
    media["ghost_overlay"] = render_ghost_overlay(results_dir / "ghost_overlay.mp4", user.xyz, user.valid, c.ref_xyz,
                                                  c.ref_valid, pr.severity, user.fps, s.ffmpeg_path)
    timings["rendering"] = time.perf_counter() - t

    dev = np.where(np.isfinite(pr.deviations), np.round(pr.deviations, 2), np.nan)
    with _warnings.catch_warnings():
        _warnings.simplefilter('ignore', RuntimeWarning)
        err = np.nanmean(np.where(np.isfinite(pr.deviations), pr.deviations, np.nan), axis=1) if dev.size else np.array([])
    stride = max(1, int(np.ceil(user.frame_count / 400)))
    analysis = {
        "scoring_version": SCORING_VERSION, "fps": user.fps, "frame_count": user.frame_count,
        "alignment": c.alignment.summary(),
        "t_ms": np.round(user.t_ms).astype(int).tolist(),
        "lag_ms": np.round(c.alignment.lag_s * 1000).astype(int).tolist(),
        "ref_index": c.alignment.ref_index.astype(int).tolist(),
        "joint_dev_deg": {n: [None if v != v else float(v) for v in dev[:, j]] for j, n in enumerate(JOINTS)},
        "severity": {n: pr.severity[:, j].astype(int).tolist() for j, n in enumerate(JOINTS)},
        "series": {"stride": stride, "t_s": [round(float(x), 3) for x in (user.t_ms / 1000)[::stride]],
                   "error_deg": [None if v != v else round(float(v), 2) for v in err[::stride]],
                   "lag_ms": np.round(c.alignment.lag_s[::stride] * 1000).astype(int).tolist()},
        "beats_s": c.rhythm_arrays.get("beats_s", []), "velocity_peaks_s": c.rhythm_arrays.get("peaks_s", []),
        "timeline": c.timeline,
        "coaching": c.coaching,
        "mistakes": c.mistakes,
        "ai_insights": ai_insights,
        "snapshots": pose_snapshots(user.xyz, user.valid, c.ref_xyz, c.ref_valid, c.timeline, user.fps),
        "timings_s": {k: round(v, 3) for k, v in timings.items()},
        "source": {"fps": seq.fps, "frames_processed": seq.frame_count, "detected_ratio": round(seq.detected_ratio, 3)},
    }
    (results_dir / "analysis.json").write_text(json.dumps(analysis), encoding="utf-8")
    joint_stats = {k: v.__dict__ for k, v in pr.joint_stats.items()}
    return AnalysisOutput(c.metrics, c.overall, joint_stats, warnings, round(pr0.duration_s, 3), media, timings,
                          timeline=c.timeline, coaching=c.coaching, mistakes=c.mistakes, ai_insights=ai_insights)


def pose_snapshots(uxyz: np.ndarray, uvalid: np.ndarray, rxyz: np.ndarray, rvalid: np.ndarray, timeline: list[dict],
                   fps: float, max_items: int = 3) -> list[dict]:
    """2D landmark numbers (torso units) of learner vs aligned reference at the top issues' peaks.

    Used by the vector PDF stick figures: numbers only, never pixels.
    """
    out = []
    items = sorted(timeline, key=lambda t: t["rank"])[:max_items] or [{"rank": 0, "peak_s": 0.0, "joint": None}]
    for t in items:
        k = int(min(max(0, round(t["peak_s"] * fps)), uxyz.shape[0] - 1))
        def pts(x, v):
            return [[round(float(p[0]), 3), round(float(p[1]), 3)] if ok and np.isfinite(p[:2]).all() else None
                    for p, ok in zip(x[k], v[k])]
        out.append({"rank": t["rank"], "t_s": round(k / fps, 3), "joint": t.get("joint"),
                    "learner": pts(uxyz, uvalid), "reference": pts(rxyz, rvalid)})
    return out
