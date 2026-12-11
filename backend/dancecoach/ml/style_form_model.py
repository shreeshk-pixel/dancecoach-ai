"""DanceCoach AI - pure-NumPy inference for the AIST++-trained style classifier and form scorer.

Runtime dependency: numpy ONLY (no PyTorch / scikit-learn / scipy).

Accepted inputs
  * MediaPipe PoseLandmarker arrays (T, 33, 4): normalised x, y, z, visibility  (kind="mediapipe")
  * AIST++ 3D keypoints (T, 17, 3) in world cm, y-up (keypoints3d / keypoints3d_optim)  (kind="aist3d")
  * COCO-17 2D keypoints (T, 17, 3): pixel x, y, confidence (e.g. AIST++ keypoints2d[view])  (kind="coco2d")

Pipeline (identical at training and inference time; the training script imports this file):
  13 COCO-compatible body joints (nose, shoulders, elbows, wrists, hips, knees, ankles) in 2D image coords
  -> low-confidence joints marked missing, interior gaps <= 0.5 s linearly interpolated
  -> centre on hip midpoint, divide by sequence-median torso length (scale + translation invariant)
  -> Savitzky-Golay smoothing (~0.3 s window, poly 2) at source fps, linear resample to 15 Hz
  -> 4 s windows (60 frames, hop 2 s) -> 163 hand-designed features per window
  -> standardise with TRAIN-set mean/std -> small MLP -> softmax, averaged over windows.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import numpy as np

TARGET_FPS = 15.0
WIN = 60  # 4 s at 15 Hz
HOP = 30  # 2 s
MIN_FRAMES = 30  # 2 s minimum clip
VIS_THR = 0.5
MAX_GAP_S = 0.5

COCO13 = [0, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
MP13 = [0, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]
NOSE, LSH, RSH, LEL, REL, LWR, RWR, LHIP, RHIP, LKN, RKN, LANK, RANK = range(13)
ANGLES = [  # (a, vertex, c) - same 8 three-point joints as dancecoach.skeleton
    (LHIP, LSH, LEL),
    (RHIP, RSH, REL),
    (LSH, LEL, LWR),
    (RSH, REL, RWR),
    (LSH, LHIP, LKN),
    (RSH, RHIP, RKN),
    (LHIP, LKN, LANK),
    (RHIP, RKN, RANK),
]
ANGLE_NAMES = [
    "spine_lean",
    "l_shoulder",
    "r_shoulder",
    "l_elbow",
    "r_elbow",
    "l_hip",
    "r_hip",
    "l_knee",
    "r_knee",
]
JOINT_NAMES = [
    "nose",
    "l_shoulder",
    "r_shoulder",
    "l_elbow",
    "r_elbow",
    "l_wrist",
    "r_wrist",
    "l_hip",
    "r_hip",
    "l_knee",
    "r_knee",
    "l_ankle",
    "r_ankle",
]
UPPER = [LEL, REL, LWR, RWR]
LOWER = [LKN, RKN, LANK, RANK]
BANDS = [(0.25, 1.0), (1.0, 2.0), (2.0, 3.0), (3.0, 4.0), (4.0, 5.0), (5.0, 7.5)]


# ----------------------------------------------------------------------------- input conversion
def facing_frame(k3: np.ndarray):
    """Return (up, left, facing) unit vectors for AIST++ y-up world keypoints (T,17,3)."""
    up = np.array([0.0, 1.0, 0.0])
    # body-left vector (hips + shoulders)
    left = (k3[:, 11] - k3[:, 12]) + (k3[:, 5] - k3[:, 6])
    left = left - np.outer(left @ up, up)
    lm = np.nanmedian(
        left / (np.linalg.norm(left, axis=1, keepdims=True) + 1e-9), axis=0
    )
    lm /= np.linalg.norm(lm) + 1e-9
    f = np.cross(lm, up)
    return up, lm, f


def project_aist3d(
    k3: np.ndarray, yaw_deg: float = 0.0, pitch_deg: float = 0.0
) -> np.ndarray:
    """Orthographic projection of (T,17,3) y-up world keypoints to image coords (x right, y down).

    yaw=0 places the camera in front of the dancer's median facing direction (dancer's left -> image right).
    """
    up, left, f = facing_frame(k3)
    y, p = np.radians(yaw_deg), np.radians(pitch_deg)
    d = -(np.cos(y) * f + np.sin(y) * left)  # camera viewing direction (horizontal)
    d = np.cos(p) * d - np.sin(p) * up  # pitch > 0: camera above, looking down
    right = np.cross(d, up)
    right /= np.linalg.norm(right)
    cam_up = np.cross(right, d)
    return np.stack([k3 @ right, -(k3 @ cam_up)], axis=-1)


def to_joints13(
    arr: np.ndarray,
    kind: str = "auto",
    width: int | None = None,
    height: int | None = None,
):
    """Return (xy (T,13,2) image-unit coords, valid (T,13) bool)."""
    a = np.asarray(arr, dtype=np.float64)
    if kind == "auto":
        kind = "mediapipe" if a.shape[1:] == (33, 4) else "aist3d"
    if kind == "mediapipe":
        if a.ndim != 3 or a.shape[1] != 33 or a.shape[2] < 3:
            raise ValueError("MediaPipe input must be (T, 33, 4)")
        xy = a[:, MP13, :2].copy()
        if width and height:
            xy[..., 0] *= width / float(
                height
            )  # aspect-correct like dancecoach.preprocess
        vis = a[:, MP13, 3] if a.shape[2] > 3 else np.ones(xy.shape[:2])
        valid = np.isfinite(xy).all(-1) & (np.nan_to_num(vis) >= VIS_THR)
    elif kind == "aist3d":
        if a.ndim != 3 or a.shape[1:] != (17, 3):
            raise ValueError("AIST++ 3D input must be (T, 17, 3)")
        xy = project_aist3d(a)[:, COCO13]
        valid = np.isfinite(xy).all(-1)
    elif kind == "coco2d":
        if a.ndim != 3 or a.shape[1] != 17:
            raise ValueError("COCO-17 2D input must be (T, 17, 2|3)")
        xy = a[:, COCO13, :2].copy()
        conf = a[:, COCO13, 2] if a.shape[2] > 2 else np.ones(xy.shape[:2])
        valid = np.isfinite(xy).all(-1) & (np.nan_to_num(conf) >= 0.3)
    else:
        raise ValueError(f"unknown kind {kind!r}")
    xy[~valid] = np.nan
    return xy, valid


# ----------------------------------------------------------------------------- preprocessing
def _savgol_kernel(window: int, poly: int = 2) -> np.ndarray:
    h = window // 2
    x = np.arange(-h, h + 1, dtype=np.float64)
    A = np.vander(x, poly + 1, increasing=True)
    return np.linalg.pinv(A)[0]


def _fill(x: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Linear-interpolate every invalid sample of a 1-D series (edges held)."""
    if v.all() or not v.any():
        return x if v.any() else np.zeros_like(x)
    idx = np.arange(len(x))
    return np.interp(idx, idx[v], x[v])


def preprocess13(xy: np.ndarray, valid: np.ndarray, fps: float):
    """-> (pose (T15,13,2) hip-centred torso units, hip (T15,2) torso units, valid15 (T15,13))."""
    T = xy.shape[0]
    if T < 2:
        raise ValueError("sequence too short")
    max_gap = max(1, int(round(MAX_GAP_S * fps)))  # noqa: RUF046
    filled = np.empty_like(xy)
    vfix = valid.copy()
    for j in range(13):
        v = valid[:, j]
        for k in range(2):
            filled[:, j, k] = _fill(xy[:, j, k], v)
        if not v.all() and v.any():  # long or edge gaps stay flagged invalid
            inv = ~v
            edges = np.flatnonzero(np.diff(np.r_[0, inv.astype(int), 0]))
            for s, e in zip(edges[::2], edges[1::2]):
                if s > 0 and e < T and (e - s) <= max_gap:
                    vfix[s:e, j] = True
    torso_ok = vfix[:, [LHIP, RHIP, LSH, RSH]].all(1)
    if torso_ok.mean() < 0.5:
        raise ValueError("hips/shoulders visible in fewer than 50% of frames")
    hip = (filled[:, LHIP] + filled[:, RHIP]) / 2
    sh = (filled[:, LSH] + filled[:, RSH]) / 2
    scale = float(np.median(np.linalg.norm(sh - hip, axis=1)[torso_ok]))
    if not np.isfinite(scale) or scale < 1e-9:
        raise ValueError("zero torso length")
    pose = (filled - hip[:, None]) / scale
    hip = hip / scale
    w = int(round(0.3 * fps)) | 1  # noqa: RUF046
    if w >= 5 and T >= w:
        ker = _savgol_kernel(w, 2)
        h = w // 2

        def sm(sig):  # sig (T, D)
            pad = np.pad(sig, ((h, h), (0, 0)), mode="edge")
            return np.stack(
                [
                    np.convolve(pad[:, d], ker[::-1], mode="valid")
                    for d in range(sig.shape[1])
                ],
                1,
            )

        pose = sm(pose.reshape(T, -1)).reshape(T, 13, 2)
        hip = sm(hip)
    n = max(1, int(np.floor(T / fps * TARGET_FPS + 1e-9)))
    src_t = np.arange(T) / fps
    dst_t = np.arange(n) / TARGET_FPS
    P = np.stack(
        [np.interp(dst_t, src_t, pose[:, j, k]) for j in range(13) for k in range(2)], 1
    ).reshape(n, 13, 2)
    H = np.stack([np.interp(dst_t, src_t, hip[:, k]) for k in range(2)], 1)
    near = np.clip(np.rint(dst_t * fps).astype(int), 0, T - 1)
    return P, H, vfix[near]


# ----------------------------------------------------------------------------- features
def _angles(P: np.ndarray) -> np.ndarray:
    T = P.shape[0]
    out = np.empty((T, 9))
    v = (P[:, LSH] + P[:, RSH]) / 2 - (P[:, LHIP] + P[:, RHIP]) / 2
    out[:, 0] = np.degrees(np.arctan2(v[:, 0], -v[:, 1]))
    for i, (a, b, c) in enumerate(ANGLES, 1):
        ba, bc = P[:, a] - P[:, b], P[:, c] - P[:, b]
        den = np.linalg.norm(ba, axis=1) * np.linalg.norm(bc, axis=1) + 1e-9
        out[:, i] = np.degrees(np.arccos(np.clip((ba * bc).sum(1) / den, -1, 1)))
    return out


def _windows(x: np.ndarray, starts, w):
    return np.stack([x[s : s + w] for s in starts])


def _corr(a, b):
    a = a - a.mean(1, keepdims=True)
    b = b - b.mean(1, keepdims=True)
    return (a * b).sum(1) / (np.sqrt((a * a).sum(1) * (b * b).sum(1)) + 1e-9)


def feature_names() -> list[str]:
    n = []
    n += [f"pos_mean_{j}_{c}" for j in JOINT_NAMES for c in "xy"]
    n += [f"pos_std_{j}_{c}" for j in JOINT_NAMES for c in "xy"]
    for a in ANGLE_NAMES:
        n += [
            f"ang_{a}_{s}"
            for s in ("mean", "std", "p10", "p90", "absvel_mean", "absvel_p90")
        ]
    n += [f"speed_mean_{j}" for j in JOINT_NAMES] + [
        f"speed_p90_{j}" for j in JOINT_NAMES
    ]
    n += ["logenergy_arms", "logenergy_legs", "logenergy_head", "logenergy_hip"]
    n += ["hip_speed_mean", "hip_std_x", "hip_std_y", "hip_vy_std"]
    n += [f"rhythm_band_{a}-{b}Hz" for a, b in BANDS] + [
        "rhythm_dom_hz",
        "rhythm_centroid_hz",
        "rhythm_autocorr_peak",
    ]
    n += [
        "coord_ul_corr0",
        "coord_ul_maxcorr",
        "coord_ul_lag_s",
        "coord_arms_lr_corr",
        "coord_legs_lr_corr",
    ]
    n += [
        "wrist_above_sh_l",
        "wrist_above_sh_r",
        "knee_width_mean",
        "knee_width_min",
        "ankle_width_mean",
        "torso_len_mean",
        "torso_len_std",
        "shoulder_width",
        "hip_width",
    ]
    return n


def window_features(P: np.ndarray, H: np.ndarray) -> np.ndarray:
    """(T,13,2) pose + (T,2) hip path at 15 Hz -> (n_windows, F) features. Fully vectorised."""
    T = P.shape[0]
    if T < MIN_FRAMES:
        raise ValueError(f"need >= {MIN_FRAMES / TARGET_FPS:.0f} s of usable pose")
    w = min(WIN, T)
    starts = list(range(0, T - w + 1, HOP)) or [0]
    if starts[-1] + w < T and T - (starts[-1] + w) >= HOP // 2:
        starts.append(T - w)
    fps = TARGET_FPS
    ang = _angles(P)
    world = P + H[:, None]
    spd = (
        np.linalg.norm(np.diff(world, axis=0, prepend=world[:1]), axis=-1) * fps
    )  # (T,13)
    spd[0] = spd[1] if T > 1 else 0
    angv = np.abs(np.diff(ang, axis=0, prepend=ang[:1])) * fps
    hipv = np.diff(H, axis=0, prepend=H[:1]) * fps
    Pw, Aw, AVw, Sw, Hw, HVw = (
        _windows(x, starts, w) for x in (P, ang, angv, spd, H, hipv)
    )
    nw = len(starts)
    f = [Pw.mean(1).reshape(nw, -1), Pw.std(1).reshape(nw, -1)]
    q = np.percentile(Aw, [10, 90], axis=1)
    aq = np.percentile(AVw, 90, axis=1)
    f.append(
        np.stack([Aw.mean(1), Aw.std(1), q[0], q[1], AVw.mean(1), aq], -1).reshape(
            nw, -1
        )
    )
    f += [Sw.mean(1), np.percentile(Sw, 90, axis=1)]

    def e(idx):
        return np.log1p((Sw[:, :, idx] ** 2).mean((1, 2)))

    f.append(
        np.stack([e(UPPER), e(LOWER), e([NOSE]), np.log1p((HVw**2).sum(-1).mean(1))], 1)
    )
    f.append(
        np.stack(
            [
                np.linalg.norm(HVw, axis=-1).mean(1),
                Hw[:, :, 0].std(1),
                Hw[:, :, 1].std(1),
                HVw[:, :, 1].std(1),
            ],
            1,
        )
    )
    s = Sw.sum(-1)
    s = s - s.mean(1, keepdims=True)
    pw = np.abs(np.fft.rfft(s, n=WIN, axis=1)) ** 2
    fr = np.fft.rfftfreq(WIN, 1 / fps)
    tot = pw[:, 1:].sum(1) + 1e-9
    bands = [pw[:, (fr >= a) & (fr < b)].sum(1) / tot for a, b in BANDS]
    dom = fr[1:][np.argmax(pw[:, 1:], 1)]
    cen = (pw[:, 1:] * fr[1:]).sum(1) / tot
    ac = []
    for lag in range(5, 31):  # periodicity 0.33-2 s
        ac.append(_corr(s[:, : w - lag], s[:, lag:]) if w - lag > 4 else np.zeros(nw))
    f.append(np.stack(bands + [dom, cen, np.max(ac, 0)], 1))
    u, lo = Sw[:, :, UPPER].mean(-1), Sw[:, :, LOWER].mean(-1)
    cc = []
    lags = range(-15, 16)
    for lag in lags:
        if lag >= 0:
            cc.append(
                _corr(u[:, lag:], lo[:, : w - lag]) if w - lag > 4 else np.zeros(nw)
            )
        else:
            cc.append(
                _corr(u[:, : w + lag], lo[:, -lag:]) if w + lag > 4 else np.zeros(nw)
            )
    cc = np.stack(cc, 1)
    best = np.array(list(lags))[np.argmax(cc, 1)]
    f.append(
        np.stack(
            [
                cc[:, 15],
                cc.max(1),
                np.abs(best) / fps,
                _corr(Sw[:, :, LWR] + Sw[:, :, LEL], Sw[:, :, RWR] + Sw[:, :, REL]),
                _corr(Sw[:, :, LANK] + Sw[:, :, LKN], Sw[:, :, RANK] + Sw[:, :, RKN]),
            ],
            1,
        )
    )
    hipw = np.linalg.norm(Pw[:, :, LHIP] - Pw[:, :, RHIP], axis=-1) + 1e-6
    torso = np.linalg.norm(
        (Pw[:, :, LSH] + Pw[:, :, RSH]) / 2 - (Pw[:, :, LHIP] + Pw[:, :, RHIP]) / 2,
        axis=-1,
    )
    kw = np.linalg.norm(Pw[:, :, LKN] - Pw[:, :, RKN], axis=-1) / hipw
    f.append(
        np.stack(
            [
                (Pw[:, :, LWR, 1] < Pw[:, :, LSH, 1]).mean(1),
                (Pw[:, :, RWR, 1] < Pw[:, :, RSH, 1]).mean(1),
                np.clip(kw, 0, 10).mean(1),
                np.clip(kw, 0, 10).min(1),
                np.clip(
                    np.linalg.norm(Pw[:, :, LANK] - Pw[:, :, RANK], axis=-1) / hipw,
                    0,
                    10,
                ).mean(1),
                torso.mean(1),
                torso.std(1),
                np.linalg.norm(Pw[:, :, LSH] - Pw[:, :, RSH], axis=-1).mean(1),
                hipw.mean(1),
            ],
            1,
        )
    )
    X = np.concatenate(f, 1)
    return np.nan_to_num(X, nan=0.0, posinf=0.0, neginf=0.0)


def extract_features(
    arr, fps: float, kind: str = "auto", width=None, height=None
) -> np.ndarray:
    xy, valid = to_joints13(arr, kind, width, height)
    P, H, _ = preprocess13(xy, valid, fps)
    return window_features(P, H)


# ----------------------------------------------------------------------------- MLP
def mlp_forward(Xs: np.ndarray, W: list, B: list) -> np.ndarray:
    h = Xs
    for i, (w, b) in enumerate(zip(W, B)):
        h = h @ w + b
        if i < len(W) - 1:
            np.maximum(h, 0, out=h)
    h = h - h.max(1, keepdims=True)
    p = np.exp(h)
    return p / p.sum(1, keepdims=True)


class NpzMLP:
    """Loads an exported model: mean, std, W0.., b0.., labels (numpy-only)."""

    def __init__(self, path):
        z = np.load(path, allow_pickle=False)
        self.mean, self.std = z["mean"].astype(np.float64), z["std"].astype(np.float64)
        n = int(z["n_layers"])
        self.W = [z[f"W{i}"].astype(np.float32) for i in range(n)]
        self.B = [z[f"b{i}"].astype(np.float32) for i in range(n)]
        self.labels = [str(s) for s in z["labels"]]
        self.meta = {k: z[k] for k in z.files if k.startswith("meta_")}

    def window_proba(self, X: np.ndarray) -> np.ndarray:
        Xs = ((X - self.mean) / self.std).astype(np.float32)
        return mlp_forward(Xs, self.W, self.B)

    def proba(self, X: np.ndarray) -> np.ndarray:
        return self.window_proba(X).mean(0)


GENRE_NAMES = {
    "gBR": "Break",
    "gPO": "Pop",
    "gLO": "Lock",
    "gMH": "Middle Hip-hop",
    "gLH": "LA Hip-hop",
    "gHO": "House",
    "gWA": "Waack",
    "gKR": "Krump",
    "gJS": "Street Jazz",
    "gJB": "Ballet Jazz",
}


class StyleFormModel:
    """High-level API used by the backend."""

    def __init__(self, style_path, form_path):
        self.style = NpzMLP(style_path)
        self.form = NpzMLP(form_path)

    def analyse(
        self, arr, fps: float, kind: str = "auto", width=None, height=None
    ) -> dict:
        X = extract_features(arr, fps, kind, width, height)
        ps = self.style.proba(X)
        pf_w = self.form.window_proba(X)
        pf = pf_w.mean(0)
        order = np.argsort(ps)[::-1]
        ci = self.form.labels.index("clean")
        return {
            "style_top3": [
                {
                    "code": self.style.labels[i],
                    "name": GENRE_NAMES.get(self.style.labels[i], self.style.labels[i]),
                    "prob": round(float(ps[i]), 4),
                }
                for i in order[:3]
            ],
            "pro_form_similarity": round(float(pf[ci]), 4),
            "mistake_likelihood": {
                lab: round(float(pf[i]), 4)
                for i, lab in enumerate(self.form.labels)
                if lab != "clean"
            },
            "window_pro_form": [round(float(x), 4) for x in pf_w[:, ci]],
            "n_windows": int(X.shape[0]),
        }


# ----------------------------------------------------------------------------- backend integration
MODEL_NAME = "aistpp_mlp_v1"
MODELS_DIR = Path(__file__).resolve().parent / "models"
STYLE_MODEL_FILE = "aistpp_style_model.npz"
FORM_MODEL_FILE = "aistpp_form_model.npz"
MIN_INSIGHT_FRAMES = 15  # raw-frame floor; the model itself needs >= 2 s of usable pose
EXPERIMENTAL_NOTE = (
    "Trained on AIST++ professional dancer keypoints (84.8% top-1 style accuracy on unseen dancers); "
    "pro-form similarity is experimental (trained with synthetic form perturbations, "
    "13.6% false-alarm rate on clean pro clips)."
)

_log = logging.getLogger(__name__)
_default_model: StyleFormModel | None = None
_default_loaded = False
_lock = threading.Lock()


def get_default_model() -> StyleFormModel | None:
    """Lazily load the bundled style + form models once; ``None`` if missing or unreadable."""
    global _default_model, _default_loaded
    if _default_loaded:
        return _default_model
    with _lock:
        if not _default_loaded:
            try:
                style_p, form_p = (
                    MODELS_DIR / STYLE_MODEL_FILE,
                    MODELS_DIR / FORM_MODEL_FILE,
                )
                _default_model = (
                    StyleFormModel(style_p, form_p)
                    if style_p.is_file() and form_p.is_file()
                    else None
                )
            except Exception:  # noqa: BLE001 - optional feature must never break the app
                _log.warning(
                    "AIST++ models could not be loaded; ai_insights disabled",
                    exc_info=True,
                )
                _default_model = None
            _default_loaded = True
    return _default_model


def reset_default_model() -> None:
    """Forget the cached singleton (used by tests)."""
    global _default_model, _default_loaded
    with _lock:
        _default_model, _default_loaded = None, False


def format_insights(raw: dict) -> dict:
    """Convert :meth:`StyleFormModel.analyse` output into the ``ai_insights`` payload."""
    top3 = [
        {"code": t["code"], "label": t["name"], "confidence": t["prob"]}
        for t in raw["style_top3"]
    ]
    signals = sorted(
        raw["mistake_likelihood"].items(), key=lambda kv: kv[1], reverse=True
    )
    return {
        "model": MODEL_NAME,
        "predicted_style": {"code": top3[0]["code"], "label": top3[0]["label"]},
        "style_confidence": top3[0]["confidence"],
        "top3_styles": top3,
        "pro_form_similarity": round(raw["pro_form_similarity"] * 100.0, 1),
        "top_form_signals": [{"signal": k, "probability": v} for k, v in signals],
        "n_windows": raw["n_windows"],
        "experimental_note": EXPERIMENTAL_NOTE,
    }


def compute_ai_insights(
    landmarks,
    fps: float,
    width: int | None = None,
    height: int | None = None,
    model: StyleFormModel | None = None,
) -> dict | None:
    """Run the bundled models on MediaPipe ``(T, 33, 4)`` landmarks.

    Returns the ``ai_insights`` dict, or ``None`` when the models are unavailable, the clip is too
    short (< 15 frames or < 2 s of usable pose) or anything fails. Never raises.
    """
    try:
        arr = np.asarray(landmarks, dtype=np.float64)
        if arr.ndim != 3 or arr.shape[0] < MIN_INSIGHT_FRAMES:
            return None
        m = model if model is not None else get_default_model()
        if m is None:
            return None
        return format_insights(m.analyse(arr, float(fps), "mediapipe", width, height))
    except Exception as exc:  # noqa: BLE001 - optional feature must never break analysis
        _log.info("ai_insights skipped: %s", exc)
        return None
