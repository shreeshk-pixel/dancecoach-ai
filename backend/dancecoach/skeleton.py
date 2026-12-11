"""MediaPipe 33-landmark skeleton: indices, bones, joint-angle definitions and angle maths."""

from __future__ import annotations

import numpy as np

NUM_LANDMARKS = 33

# MediaPipe Pose landmark indices used by DanceCoach AI.
NOSE = 0
L_SHOULDER, R_SHOULDER = 11, 12
L_ELBOW, R_ELBOW = 13, 14
L_WRIST, R_WRIST = 15, 16
L_HIP, R_HIP = 23, 24
L_KNEE, R_KNEE = 25, 26
L_ANKLE, R_ANKLE = 27, 28
L_HEEL, R_HEEL = 29, 30
L_FOOT, R_FOOT = 31, 32

# Bones drawn in the skeleton video (pairs of landmark indices).
BONES: list[tuple[int, int]] = [
    (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
    (11, 23), (12, 24), (23, 24),
    (23, 25), (25, 27), (27, 29), (29, 31), (27, 31),
    (24, 26), (26, 28), (28, 30), (30, 32), (28, 32),
    (0, 11), (0, 12),
]

# Three-point joint angles (a, vertex, c) in degrees, range [0, 180].
THREE_POINT_JOINTS: dict[str, tuple[int, int, int]] = {
    "left_shoulder": (L_HIP, L_SHOULDER, L_ELBOW),
    "right_shoulder": (R_HIP, R_SHOULDER, R_ELBOW),
    "left_elbow": (L_SHOULDER, L_ELBOW, L_WRIST),
    "right_elbow": (R_SHOULDER, R_ELBOW, R_WRIST),
    "left_hip": (L_SHOULDER, L_HIP, L_KNEE),
    "right_hip": (R_SHOULDER, R_HIP, R_KNEE),
    "left_knee": (L_HIP, L_KNEE, L_ANKLE),
    "right_knee": (R_HIP, R_KNEE, R_ANKLE),
}

# Ordered joint names (spine first). Matches the joint_stats CHECK list (ankles reserved for 3B).
JOINTS: list[str] = ["spine", *THREE_POINT_JOINTS.keys()]

# Vertex landmark used to colour each joint in the skeleton video.
JOINT_VERTEX: dict[str, int] = {name: v for name, (_, v, _) in THREE_POINT_JOINTS.items()}

# Left/right landmark pairs used for mirroring.
LR_PAIRS: list[tuple[int, int]] = [
    (1, 4), (2, 5), (3, 6), (7, 8), (9, 10), (11, 12), (13, 14), (15, 16), (17, 18),
    (19, 20), (21, 22), (23, 24), (25, 26), (27, 28), (29, 30), (31, 32),
]


def angle_3pt(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Return the angle ABC in degrees for arrays of 2D/3D points (vectorised over leading axes).

    Zero-length segments return NaN instead of raising or producing a warning.
    """
    ba = np.asarray(a, dtype=np.float64) - np.asarray(b, dtype=np.float64)
    bc = np.asarray(c, dtype=np.float64) - np.asarray(b, dtype=np.float64)
    nba = np.linalg.norm(ba, axis=-1)
    nbc = np.linalg.norm(bc, axis=-1)
    denom = nba * nbc
    with np.errstate(invalid="ignore", divide="ignore"):
        cos = np.sum(ba * bc, axis=-1) / denom
    cos = np.clip(cos, -1.0, 1.0)
    out = np.degrees(np.arccos(cos))
    return np.where(denom > 1e-9, out, np.nan)


def spine_lean(shoulder_mid: np.ndarray, hip_mid: np.ndarray) -> np.ndarray:
    """Signed torso lean from vertical in degrees (image coords, y down). 0 = upright.

    Positive means the shoulders are to the image-right of the hips. Signed so that a
    mirrored lean is distinguishable from the original.
    """
    v = np.asarray(shoulder_mid, dtype=np.float64) - np.asarray(hip_mid, dtype=np.float64)
    norm = np.linalg.norm(v[..., :2], axis=-1)
    ang = np.degrees(np.arctan2(v[..., 0], -v[..., 1]))
    return np.where(norm > 1e-9, ang, np.nan)


def joint_angles(xy: np.ndarray, valid: np.ndarray | None = None) -> np.ndarray:
    """Compute the 9 joint angles for every frame.

    Args:
        xy: array (T, 33, >=2) of landmark coordinates (only x, y are used; 2D angles are
            more stable than MediaPipe's estimated z).
        valid: optional bool array (T, 33); an angle is NaN when any landmark it uses is invalid.

    Returns:
        Array (T, len(JOINTS)) of angles in degrees, NaN where undefined.
    """
    xy = np.asarray(xy, dtype=np.float64)[..., :2]
    t = xy.shape[0]
    out = np.full((t, len(JOINTS)), np.nan)
    sh_mid = (xy[:, L_SHOULDER] + xy[:, R_SHOULDER]) / 2
    hip_mid = (xy[:, L_HIP] + xy[:, R_HIP]) / 2
    out[:, 0] = spine_lean(sh_mid, hip_mid)
    if valid is not None:
        ok = valid[:, [L_SHOULDER, R_SHOULDER, L_HIP, R_HIP]].all(axis=1)
        out[~ok, 0] = np.nan
    for j, (a, b, c) in enumerate(THREE_POINT_JOINTS.values(), start=1):
        out[:, j] = angle_3pt(xy[:, a], xy[:, b], xy[:, c])
        if valid is not None:
            ok = valid[:, a] & valid[:, b] & valid[:, c]
            out[~ok, j] = np.nan
    return out
