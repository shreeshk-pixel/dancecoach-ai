"""Skeleton drawing primitives with green/yellow/red joint colouring (plus shape encoding)."""

from __future__ import annotations

import cv2
import numpy as np

from ..skeleton import BONES, JOINT_VERTEX, JOINTS, L_HIP, L_SHOULDER, R_HIP, R_SHOULDER

# Design tokens (Phase 2 section 6.1) in OpenCV BGR order.
BG = (38, 16, 11)            # --bg-base #0B1026
PANEL = (61, 27, 20)         # --bg-surface #141B3D
TEXT = (246, 234, 232)       # --text-primary #E8EAF6
MUTED = (209, 171, 163)      # --text-muted #A3ABD1
TEAL = (191, 212, 45)        # --teal-400 #2DD4BF (reference skeleton)
PINK = (168, 92, 255)        # --pink-400 #FF5CA8
SEVERITY_BGR = {0: (153, 211, 52), 1: (36, 191, 251), 2: (133, 113, 251), -1: (120, 110, 100)}  # ok/warn/bad/unknown


def severity_colour(sev: int) -> tuple[int, int, int]:
    """BGR colour for a severity level (0 green, 1 yellow, 2 red, -1 grey)."""
    return SEVERITY_BGR.get(int(sev), SEVERITY_BGR[-1])


def colour_for_deviation(dev_deg: float, yellow: float, red: float) -> tuple[int, int, int]:
    """Map a deviation in degrees to a severity colour using the difficulty band."""
    if dev_deg != dev_deg:  # NaN
        return SEVERITY_BGR[-1]
    return severity_colour(0 if dev_deg <= yellow else 1 if dev_deg <= red else 2)


def to_pixels(xyz: np.ndarray, centre: tuple[int, int], px_per_unit: float) -> np.ndarray:
    """Normalised (torso-unit, hip-centred) coordinates -> integer pixel coordinates."""
    xy = np.asarray(xyz)[:, :2] * px_per_unit + np.array(centre)
    return np.nan_to_num(xy, nan=-1e4).astype(int)


def draw_skeleton(img: np.ndarray, xyz: np.ndarray, valid: np.ndarray, centre: tuple[int, int],
                  px_per_unit: float, bone_colour: tuple[int, int, int],
                  joint_severity: dict[str, int] | None = None) -> None:
    """Draw bones and (optionally severity-coloured) joint markers onto ``img`` in place.

    Severity is double-encoded for colour-blind users: circle = on track, triangle = check,
    square = fix.
    """
    pts = to_pixels(xyz, centre, px_per_unit)
    for a, b in BONES:
        if valid[a] and valid[b]:
            cv2.line(img, tuple(pts[a]), tuple(pts[b]), bone_colour, 4, cv2.LINE_AA)
    if valid[0]:
        cv2.circle(img, tuple(pts[0]), 14, bone_colour, 3, cv2.LINE_AA)
    if valid[[L_SHOULDER, R_SHOULDER, L_HIP, R_HIP]].all():
        sh = ((pts[L_SHOULDER] + pts[R_SHOULDER]) / 2).astype(int)
        hp = ((pts[L_HIP] + pts[R_HIP]) / 2).astype(int)
        sev = (joint_severity or {}).get("spine", -1)
        cv2.line(img, tuple(sh), tuple(hp), severity_colour(sev) if joint_severity else bone_colour, 2, cv2.LINE_AA)
    if joint_severity is None:
        return
    for name in JOINTS[1:]:
        v = JOINT_VERTEX[name]
        if not valid[v]:
            continue
        sev = joint_severity.get(name, -1)
        c, (x, y) = severity_colour(sev), pts[v]
        if sev == 2:
            cv2.rectangle(img, (x - 8, y - 8), (x + 8, y + 8), c, -1)
        elif sev == 1:
            tri = np.array([[x, y - 10], [x - 9, y + 7], [x + 9, y + 7]], np.int32)
            cv2.fillPoly(img, [tri], c)
        else:
            cv2.circle(img, (x, y), 8, c, -1, cv2.LINE_AA)
