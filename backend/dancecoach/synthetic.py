"""Deterministic synthetic dancer generator (2D forward kinematics -> 33 MediaPipe landmarks).

Used for (a) the demo reference library, so the MVP works without copyrighted AIST++ videos,
and (b) deterministic unit/sanity tests. Synthetic motion is clearly labelled as such; it is
not professional choreography.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np

from .pose_types import PoseSequence

Motion = dict[str, Callable[[float], float]]

# Segment lengths in image-height units (roughly adult proportions).
TORSO, UPPER_ARM, FOREARM, THIGH, SHIN, SHOULDER_W, HIP_W, HEAD = 0.20, 0.11, 0.10, 0.15, 0.15, 0.10, 0.07, 0.06


def _rot(angle_deg: float) -> np.ndarray:
    """Unit vector pointing 'down' (image +y) rotated by angle_deg (positive = toward image-right)."""
    a = math.radians(angle_deg)
    return np.array([math.sin(a), math.cos(a)])


def pose_frame(p: dict[str, float]) -> np.ndarray:
    """Build one (33, 4) landmark frame from joint parameters (degrees, image units).

    Parameters: cx, cy (hip midpoint), lean (torso lean, + = right), l_sh / r_sh (arm abduction
    from hanging, +outward), l_el / r_el (elbow flex), l_hip / r_hip (thigh abduction, +outward),
    l_kn / r_kn (knee flex).
    """
    lm = np.zeros((33, 4))
    lm[:, 3] = 0.99
    hip = np.array([p["cx"], p["cy"]])
    up = -_rot(p.get("lean", 0.0))  # torso direction (up)
    sh_mid = hip + up * TORSO
    right = np.array([-up[1], up[0]]) * -1  # perpendicular, image-left for the dancer's left side
    l_sh, r_sh = sh_mid + right * SHOULDER_W / 2, sh_mid - right * SHOULDER_W / 2
    l_hp, r_hp = hip + right * HIP_W / 2, hip - right * HIP_W / 2
    lean = p.get("lean", 0.0)
    # Dancer faces camera: dancer's left appears on image-right (+x).
    l_el = l_sh + _rot(lean + p["l_sh"]) * UPPER_ARM
    r_el = r_sh + _rot(lean - p["r_sh"]) * UPPER_ARM
    l_wr = l_el + _rot(lean + p["l_sh"] + p["l_el"]) * FOREARM
    r_wr = r_el + _rot(lean - p["r_sh"] - p["r_el"]) * FOREARM
    l_kn = l_hp + _rot(p["l_hip"]) * THIGH
    r_kn = r_hp + _rot(-p["r_hip"]) * THIGH
    l_an = l_kn + _rot(p["l_hip"] - p["l_kn"]) * SHIN
    r_an = r_kn + _rot(-p["r_hip"] + p["r_kn"]) * SHIN
    head = sh_mid + up * HEAD
    pts = {
        0: head, 11: l_sh, 12: r_sh, 13: l_el, 14: r_el, 15: l_wr, 16: r_wr,
        23: l_hp, 24: r_hp, 25: l_kn, 26: r_kn, 27: l_an, 28: r_an,
    }
    for i, off in zip(range(1, 11), [(0.01, -0.01), (0.015, -0.01), (0.02, -0.01), (-0.01, -0.01), (-0.015, -0.01),
                                       (-0.02, -0.01), (0.03, 0.0), (-0.03, 0.0), (0.01, 0.015), (-0.01, 0.015)]):
        pts[i] = head + np.array(off)
    for i, base in zip(range(17, 23), [l_wr, r_wr, l_wr, r_wr, l_wr, r_wr]):
        pts[i] = base + (base - (l_el if i % 2 else r_el)) * 0.15
    pts[29], pts[30] = l_an + np.array([0.0, 0.02]), r_an + np.array([0.0, 0.02])
    pts[31], pts[32] = l_an + np.array([0.03, 0.025]), r_an + np.array([-0.03, 0.025])
    for i, xy in pts.items():
        lm[i, 0], lm[i, 1] = xy
    return lm


def _base(t: float) -> dict[str, float]:
    return {"cx": 0.5, "cy": 0.55, "lean": 0.0, "l_sh": 15.0, "r_sh": 15.0, "l_el": 10.0, "r_el": 10.0,
            "l_hip": 5.0, "r_hip": 5.0, "l_kn": 5.0, "r_kn": 5.0}


ROUTINES: dict[str, dict] = {
    "demo-arm-waves": {
        "title": "Demo: Arm waves (synthetic)", "style": "freestyle", "bpm": 100.0, "difficulty": "beginner",
        "motion": lambda t, w=2 * math.pi * 100 / 60 / 2: {
            "l_sh": 90 + 60 * math.sin(w * t), "r_sh": 90 - 60 * math.sin(w * t),
            "l_el": 30 + 30 * math.sin(2 * w * t), "r_el": 30 + 30 * math.cos(2 * w * t),
        },
    },
    "demo-step-touch": {
        "title": "Demo: Step touch groove (synthetic)", "style": "pop", "bpm": 110.0, "difficulty": "intermediate",
        "motion": lambda t, w=2 * math.pi * 110 / 60 / 2: {
            "cx": 0.5 + 0.06 * math.sin(w * t), "lean": 8 * math.sin(w * t),
            "l_hip": 5 + 20 * max(0.0, math.sin(w * t)), "r_hip": 5 + 20 * max(0.0, -math.sin(w * t)),
            "l_kn": 5 + 35 * max(0.0, math.sin(w * t)), "r_kn": 5 + 35 * max(0.0, -math.sin(w * t)),
            "l_sh": 40 + 30 * math.sin(w * t), "r_sh": 40 - 30 * math.sin(w * t), "l_el": 70, "r_el": 70,
        },
    },
    "demo-squat-reach": {
        "title": "Demo: Squat and reach (synthetic)", "style": "fitness-dance", "bpm": 90.0, "difficulty": "pro",
        "motion": lambda t, w=2 * math.pi * 90 / 60 / 4: {
            "cy": 0.55 + 0.05 * (1 - math.cos(w * t)) / 2,
            "l_kn": 5 + 70 * (1 - math.cos(w * t)) / 2, "r_kn": 5 + 70 * (1 - math.cos(w * t)) / 2,
            "l_hip": 10 + 15 * (1 - math.cos(w * t)) / 2, "r_hip": 10 + 15 * (1 - math.cos(w * t)) / 2,
            "l_sh": 160 - 120 * (1 - math.cos(w * t)) / 2, "r_sh": 20 + 20 * math.sin(2 * w * t),
            "l_el": 10, "r_el": 50 + 40 * math.sin(w * t), "lean": -12 * math.sin(w * t),
        },
    },
}


def generate(motion: Callable[[float], dict[str, float]], duration_s: float, fps: float = 30.0,
             width: int = 640, height: int = 480, time_scale: float = 1.0, noise_std: float = 0.0,
             seed: int = 0) -> PoseSequence:
    """Generate a PoseSequence from a motion function.

    Args:
        motion: t (seconds) -> partial parameter dict overriding the neutral stance.
        duration_s: clip length in seconds.
        fps: frame rate.
        width, height: virtual image size; x is stored divided by width like MediaPipe output.
        time_scale: >1 plays the motion faster (used for time-stretch tests).
        noise_std: Gaussian jitter added to x, y (image-height units), deterministic by ``seed``.
    """
    rng = np.random.default_rng(seed)
    n = int(round(duration_s * fps))
    frames = np.zeros((n, 33, 4))
    for i in range(n):
        t = i / fps * time_scale
        p = _base(t)
        p.update(motion(t))
        frames[i] = pose_frame(p)
    if noise_std > 0:
        frames[:, :, :2] += rng.normal(0, noise_std, size=(n, 33, 2))
    # Convert image-height units -> MediaPipe-style normalised x (divide by width/height ratio).
    frames[:, :, 0] = frames[:, :, 0] * height / width + (1 - height / width) / 2
    return PoseSequence(frames, fps, width, height, n)


def routine_sequence(slug: str, duration_s: float = 12.0, fps: float = 30.0, **kw) -> PoseSequence:
    """Generate the PoseSequence for one named demo routine."""
    return generate(ROUTINES[slug]["motion"], duration_s, fps, **kw)
