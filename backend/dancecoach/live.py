"""Real-time live coaching (Phase 3D): per-frame posture score against the current reference frame.

Pure module (no web code). For each incoming learner frame (33 MediaPipe landmarks, normalised image
coordinates + visibility):
  1. aspect-correct x by width/height and compute the 9 joint angles (2D, like the offline pipeline);
  2. expected reference frame k0 = round(t_s * ref_fps) mod T_ref (the routine loops);
  3. search a window k0 +/- ``search_s`` (default 0.75 s, PLACEHOLDER) for the reference frame whose angles
     are closest (mean |deviation| over joints valid in both) - a cheap online stand-in for DTW that tolerates
     the learner being a little early/late;
  4. live posture score = mean posture sub-score (same piecewise-linear band rule as the offline Posture
     metric, so it is bounded to [0, 100]) over joints valid in both frames (>= ``min_joints`` required);
  5. worst joint = largest |deviation|; a short cue is generated from its sign (same wording rules as the
     offline feedback engine); smoothed score = exponential moving average (alpha 0.3).
Frames are never stored; only the latest score state is kept.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .config import DIFFICULTY_BANDS, Band, Difficulty, PreprocessConfig
from .feedback import JOINT_LABELS
from .metrics.posture import subscore
from .pose_types import PoseSequence
from .preprocess import aspect_correct, mirror_lr, preprocess
from .skeleton import JOINTS, NUM_LANDMARKS, joint_angles

VIS_THRESHOLD = 0.5


def live_cue(joint: str, signed_deg: float, band: Band) -> str:
    """Short present-tense cue for the worst joint (signed = learner angle - reference angle)."""
    a = abs(float(signed_deg))
    if a <= band.yellow:
        return "Looking good — keep matching the reference."
    label = JOINT_LABELS.get(joint, joint.replace("_", " ").capitalize())
    if joint == "spine":
        return f"Torso leaning {a:.0f}° off — stack your chest over your hips."
    if joint.endswith("shoulder"):
        return f"{label} {a:.0f}° too low — lift from the shoulder." if signed_deg < 0 else \
            f"{label} {a:.0f}° too high — lower it a little."
    if joint.endswith("elbow"):
        return f"{label} {a:.0f}° too bent — extend the arm." if signed_deg < 0 else \
            f"{label} {a:.0f}° too straight — soften the elbow."
    if joint.endswith("knee"):
        return f"{label} {a:.0f}° too bent — rise up slightly." if signed_deg < 0 else \
            f"{label} {a:.0f}° too straight — bend the knee more."
    if joint.endswith("hip"):
        return f"{label} {a:.0f}° too folded — open the hip, stand taller." if signed_deg < 0 else \
            f"{label} {a:.0f}° too open — lift the knee or hinge a little."
    return f"{label} off by {a:.0f}° — match the reference shape."


def parse_landmarks(raw) -> np.ndarray:
    """Validate a JSON landmark list -> (33, 4) float array (x, y, z, visibility). Raises ValueError."""
    a = np.asarray(raw, dtype=np.float64)
    if a.ndim != 2 or a.shape[0] != NUM_LANDMARKS or a.shape[1] not in (2, 3, 4):
        raise ValueError(f"expected {NUM_LANDMARKS} landmarks of [x, y, (z), (visibility)], got shape {a.shape}")
    out = np.zeros((NUM_LANDMARKS, 4))
    out[:, 3] = 1.0
    out[:, : a.shape[1]] = a
    if not np.isfinite(out).all():
        raise ValueError("landmarks must be finite numbers")
    if np.abs(out[:, :2]).max() > 10:
        raise ValueError("landmarks must be normalised image coordinates (roughly 0..1)")
    return out


@dataclass
class LiveScorer:
    """Stateful per-connection scorer. Create once per WebSocket with the routine's reference pose."""

    ref_seq: PoseSequence
    difficulty: Difficulty = Difficulty.INTERMEDIATE
    mirror: bool = False
    search_s: float = 0.75
    min_joints: int = 5
    alpha: float = 0.3
    preprocess_cfg: PreprocessConfig = field(default_factory=PreprocessConfig)

    def __post_init__(self) -> None:
        ref = preprocess(self.ref_seq, self.preprocess_cfg)
        self.ref_fps = ref.fps
        self.ref_angles = joint_angles(ref.xyz, ref.valid)  # (T_ref, J)
        self.band = DIFFICULTY_BANDS[self.difficulty]
        self.frame_idx = 0
        self.smoothed: float | None = None

    @property
    def ref_frames(self) -> int:
        return int(self.ref_angles.shape[0])

    def reset(self) -> None:
        self.frame_idx, self.smoothed = 0, None

    def user_angles(self, lm: np.ndarray, width: int, height: int) -> np.ndarray:
        xyz = aspect_correct(lm[None], max(1, int(width)), max(1, int(height)))
        valid = lm[None, :, 3] >= VIS_THRESHOLD
        if self.mirror:
            xyz, valid = mirror_lr(xyz, valid)
        return joint_angles(xyz, valid)[0]

    def score(self, lm: np.ndarray, t_ms: float | None = None, width: int = 640, height: int = 480) -> dict:
        idx = self.frame_idx
        self.frame_idx += 1
        t_s = (float(t_ms) / 1000.0) if t_ms is not None else idx / self.ref_fps
        ua = self.user_angles(lm, width, height)
        n = self.ref_frames
        k0 = int(round(t_s * self.ref_fps)) % n
        w = max(0, int(round(self.search_s * self.ref_fps)))
        cand = np.arange(k0 - w, k0 + w + 1) % n
        dev = ua[None, :] - self.ref_angles[cand]                       # (C, J) signed
        ok = np.isfinite(dev)
        nvalid = ok.sum(axis=1)
        base = {"type": "score", "frame_idx": idx, "t_ms": round(t_s * 1000), "expected_ref_frame": k0}
        if nvalid.max(initial=0) < self.min_joints:
            return {**base, "person_detected": bool(np.isfinite(ua).sum() >= self.min_joints), "ref_frame_idx": None,
                    "live_posture_score": None, "smoothed_score": self.smoothed, "worst_joint": None,
                    "error_deg": None, "signed_error_deg": None, "joint_errors_deg": {},
                    "cue": "Step back so your whole body (shoulders to ankles) is in the frame."}
        total = np.sum(np.abs(np.where(ok, dev, 0.0)), axis=1)
        mean_abs = np.where(nvalid >= self.min_joints, total / np.maximum(nvalid, 1), np.inf)
        best = int(np.argmin(mean_abs))
        d = dev[best]
        good = np.isfinite(d)
        live = float(np.clip(np.mean(subscore(np.abs(d[good]), self.band)), 0.0, 100.0))
        self.smoothed = live if self.smoothed is None else self.alpha * live + (1 - self.alpha) * self.smoothed
        wj = int(np.argmax(np.where(good, np.abs(np.nan_to_num(d)), -1.0)))
        joint = JOINTS[wj]
        return {**base, "person_detected": True, "ref_frame_idx": int(cand[best]),
                "live_posture_score": round(live, 2), "smoothed_score": round(float(self.smoothed), 2),
                "worst_joint": joint, "error_deg": round(float(abs(d[wj])), 2), "signed_error_deg": round(float(d[wj]), 2),
                "joint_errors_deg": {JOINTS[j]: round(float(abs(d[j])), 1) for j in range(len(JOINTS)) if good[j]},
                "cue": live_cue(joint, float(d[wj]), self.band)}
