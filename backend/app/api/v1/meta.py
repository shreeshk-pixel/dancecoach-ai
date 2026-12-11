"""M1 GET /meta: limits and feature flags read by the UI."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ...context import AppContext
from ...schemas import Meta
from .deps import get_ctx

router = APIRouter(tags=["meta"])


@router.get("/meta", response_model=Meta)
def meta(ctx: AppContext = Depends(get_ctx)) -> Meta:
    s = ctx.settings
    return Meta(app_version=s.app_version, auth_mode=s.auth_mode, guest_mode=s.guest_mode,
                llm_enabled=s.llm_enabled,
                limits={"max_upload_mb": s.max_upload_mb, "min_duration_s": s.min_duration_s,
                        "max_duration_s": s.max_duration_s, "max_music_mb": s.max_music_mb},
                allowed_video_extensions=s.allowed_video_extensions,
                difficulties=["beginner", "intermediate", "pro"], default_difficulty="intermediate",
                pipeline_fps=s.target_fps)


FORMULAS = [
    {"key": "posture", "label": "Posture", "summary": "Joint-angle difference (spine lean, shoulders, elbows, hips, knees) after DTW alignment.",  # noqa: E501
     "formula_md": "d = |angle_you - angle_ref| per joint and frame. s(d)=100 if d<=yellow; 100-50(d-yellow)/(red-yellow) if d<=red; 50-50(d-red)/red if d<=2red; else 0. Posture = mean over joints of mean s."},  # noqa: E501
    {"key": "synchronization", "label": "Synchronization", "summary": "How closely your timing follows the reference (DTW distance and lag).",  # noqa: E501
     "formula_md": "100 x (0.5 ramp(normalised DTW distance) + 0.5 ramp(median |local lag|)); lag is measured against the tempo-normalised diagonal."},  # noqa: E501
    {"key": "body_movement", "label": "Body movement", "summary": "Cosine similarity of limb directions and of movement trajectories.",  # noqa: E501
     "formula_md": "100 x (0.5 mean clip((cos_pose-f_p)/(1-f_p)) + 0.5 mean clip((cos_traj-f_v)/(1-f_v))), on DTW-aligned frames; cos_pose over 8 unit limb vectors, cos_traj over 0.2 s landmark displacements."},  # noqa: E501
    {"key": "rhythm", "label": "Rhythm", "summary": "How well your movement-speed peaks land on the music beats (librosa).",
     "formula_md": "h = max(0, 1-|peak-beat|/tol); raw = 100 x (0.6 mean h + 0.4 beat recall); Rhythm = min(100, 100 raw_you / raw_reference). No audio: routine-BPM grid; no BPM either: not available, weight redistributed."},  # noqa: E501
    {"key": "balance", "label": "Balance", "summary": "Hip sway, torso lean and standing-foot steadiness compared with the reference.",  # noqa: E501
     "formula_md": "100 x (0.4 ramp(RMS hip-path deviation) + 0.3 ramp(mean excess |torso lean|) + 0.3 ramp(excess standing-ankle speed))."},  # noqa: E501
]


@router.get("/meta/scoring")
def scoring_meta() -> dict:
    """M2: formulas, default weights and difficulty thresholds (all thresholds PLACEHOLDER)."""
    from dataclasses import asdict

    from dancecoach import SCORING_VERSION
    from dancecoach.config import DEFAULT_WEIGHTS, DIFFICULTY_BANDS, TOLERANCES

    return {"scoring_version": SCORING_VERSION, "default_weights": DEFAULT_WEIGHTS,
            "difficulty_bands_deg": {d.value: asdict(b) for d, b in DIFFICULTY_BANDS.items()},
            "tolerances": {d.value: asdict(t) for d, t in TOLERANCES.items()},
            "ramp": "ramp(x, good, bad) = 1 if x <= good, 0 if x >= bad, linear between",
            "metrics": FORMULAS, "note": "Thresholds are PLACEHOLDER: calibrated on synthetic sanity data only."}
