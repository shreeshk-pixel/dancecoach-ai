"""Train and evaluate a dance-style classifier on pose sequences (Phase 3D stretch).

NO DATASET IS BUNDLED AND NO MODEL HAS BEEN TRAINED ON REAL DATA YET. The only runs so far used the tiny
synthetic set (``--synthetic``) to prove the pipeline end to end; those numbers say nothing about real
accuracy. AIST++ / AIST Dance DB are licensed for research / non-commercial use with attribution:
download them yourself after accepting the terms, keep them out of Git, and cite them.

Data sources (pick one):
  --data-dir DIR        DIR/<style>/*.json, each a DanceCoach pose file (``dancecoach.pose.v1``, 33 MediaPipe
                        landmarks; produce them with scripts/build_reference_library.py or PoseExtractor).
  --aist-dir DIR        AIST++ 2D keypoint pickles (``keypoints2d/<sequence>.pkl``; key ``keypoints2d`` with shape
                        (views, frames, 17, 3) COCO-17 in pixels at 60 fps, 1920x1080). Style = the genre code in the
                        file name (gBR, gPO, ...). Format details are VERIFY: written from the AIST++ API docs, not
                        tested on the real files. Pickles can run code when loaded: only load files you downloaded
                        yourself from the official source.
  --synthetic N         N synthetic clips per demo routine (3 classes) for smoke tests.

Features (per window of --window-s seconds, after the normal DanceCoach preprocessing at 15 fps):
  9 joint angles x {mean, std, 10th pct, 90th pct, mean |angular velocity|}, movement speed {mean, std, 90th pct},
  dominant movement frequency (Hz), hip-path std (x, y), upper/lower-body speed ratio  -> 52 numbers.
Split: stratified by *sequence* (all windows of one clip stay on the same side), so no clip leaks across
train/test. Models: logreg (default), rf, mlp (scikit-learn; no PyTorch needed).

Outputs in --out-dir: metrics.json (accuracy, macro-F1, per-class report, confusion matrix, split sizes),
confusion_matrix.json, report.txt and model.joblib.

Windows example (from backend\\):
  python scripts\\train_style_classifier.py --synthetic 6 --out-dir ..\\data\\style_model_demo
  python scripts\\train_style_classifier.py --data-dir D:\\poses_by_style --model rf --out-dir ..\\data\\style_model
"""

from __future__ import annotations

import argparse
import json
import pickle
import random
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dancecoach import synthetic  # noqa: E402
from dancecoach.aligner import KEY_LANDMARKS  # noqa: E402
from dancecoach.pose_types import PoseSequence  # noqa: E402
from dancecoach.preprocess import preprocess  # noqa: E402
from dancecoach.skeleton import JOINTS, NUM_LANDMARKS, joint_angles  # noqa: E402

AIST_GENRES = {"gBR": "break", "gPO": "pop", "gLO": "lock", "gMH": "middle_hiphop", "gLH": "la_hiphop",
               "gHO": "house", "gWA": "waack", "gKR": "krump", "gJS": "street_jazz", "gJB": "ballet_jazz"}  # VERIFY
COCO17_TO_MP33 = {0: 0, 5: 11, 6: 12, 7: 13, 8: 14, 9: 15, 10: 16, 11: 23, 12: 24, 13: 25, 14: 26, 15: 27, 16: 28}
UPPER = [11, 12, 13, 14, 15, 16]
LOWER = [23, 24, 25, 26, 27, 28]
FEATURE_NAMES = ([f"{j}_{s}" for j in JOINTS for s in ("mean", "std", "p10", "p90", "absvel")]
                 + ["speed_mean", "speed_std", "speed_p90", "dominant_freq_hz", "hip_std_x", "hip_std_y",
                    "upper_lower_speed_ratio"])


def coco17_to_mp33(kp: np.ndarray, width: int, height: int) -> np.ndarray:
    """(T, 17, 3) COCO keypoints in pixels (x, y, score) -> (T, 33, 4) MediaPipe-style normalised landmarks."""
    kp = np.asarray(kp, dtype=np.float64)
    out = np.full((kp.shape[0], NUM_LANDMARKS, 4), np.nan)
    out[..., 3] = 0.0
    for c, m in COCO17_TO_MP33.items():
        out[:, m, 0] = kp[:, c, 0] / width
        out[:, m, 1] = kp[:, c, 1] / height
        out[:, m, 2] = 0.0
        out[:, m, 3] = kp[:, c, 2] if kp.shape[2] > 2 else 1.0
    return out


def window_features(seq: PoseSequence, window_s: float = 4.0) -> np.ndarray:
    """(n_windows, 52) feature matrix for one sequence (windows overlap by half)."""
    p = preprocess(seq)
    ang = joint_angles(p.xyz, p.valid)
    hip = p.hip_path if p.hip_path is not None else np.zeros((p.frame_count, 2))
    pts = p.xyz[:, :, :2] + np.nan_to_num(hip)[:, None, :]
    vel = np.linalg.norm(np.diff(pts, axis=0), axis=-1) * p.fps          # (T-1, 33)
    vel = np.vstack([vel[:1], vel]) if len(vel) else np.zeros((1, NUM_LANDMARKS))
    w = max(4, int(round(window_s * p.fps)))
    starts = list(range(0, max(1, p.frame_count - w + 1), max(1, w // 2))) or [0]
    rows = []
    for s in starts:
        a, v, h = ang[s:s + w], vel[s:s + w], hip[s:s + w]
        f = []
        for j in range(a.shape[1]):
            x = a[:, j][np.isfinite(a[:, j])]
            if x.size < 2:
                f += [0.0] * 5
                continue
            f += [x.mean(), x.std(), np.percentile(x, 10), np.percentile(x, 90), np.mean(np.abs(np.diff(x))) * p.fps]
        sp = np.nansum(np.where(np.isfinite(v[:, KEY_LANDMARKS]), v[:, KEY_LANDMARKS], 0), axis=1)
        spec = np.abs(np.fft.rfft(sp - sp.mean())) if sp.size >= 4 else np.zeros(1)
        freqs = np.fft.rfftfreq(sp.size, 1 / p.fps) if sp.size >= 4 else np.zeros(1)
        dom = float(freqs[1:][np.argmax(spec[1:])]) if spec.size > 1 else 0.0
        up = np.nanmean(v[:, UPPER]) if np.isfinite(v[:, UPPER]).any() else 0.0
        lo = np.nanmean(v[:, LOWER]) if np.isfinite(v[:, LOWER]).any() else 0.0
        f += [sp.mean(), sp.std(), np.percentile(sp, 90), dom, float(np.nanstd(h[:, 0])), float(np.nanstd(h[:, 1])),
              float(up / lo) if lo > 1e-6 else 0.0]
        rows.append(np.nan_to_num(np.asarray(f, dtype=np.float64)))
    return np.vstack(rows)


def load_folder(root: Path) -> list[tuple[str, str, PoseSequence]]:
    out = []
    for d in sorted(p for p in Path(root).iterdir() if p.is_dir()):
        for f in sorted(d.glob("*.json")):
            out.append((d.name, f"{d.name}/{f.name}", PoseSequence.load_json(f)))
    return out


def load_aist(root: Path, view: int = 0, width: int = 1920, height: int = 1080, fps: float = 60.0):
    out = []
    for f in sorted(Path(root).rglob("*.pkl")):
        m = re.match(r"(g[A-Z]{2})_", f.name)
        if not m or m.group(1) not in AIST_GENRES:
            continue
        with open(f, "rb") as fh:
            d = pickle.load(fh)  # noqa: S301 - user-downloaded official AIST++ files only (see docstring)
        kp = np.asarray(d["keypoints2d"])[view]
        out.append((AIST_GENRES[m.group(1)], f.name, PoseSequence(coco17_to_mp33(kp, width, height), fps, width, height,
                                                                 len(kp))))
    return out


def make_synthetic(n_per_class: int, seed: int = 0, duration_s: float = 8.0):
    rng = random.Random(seed)
    out = []
    for slug, spec in synthetic.ROUTINES.items():
        for i in range(n_per_class):
            ts = rng.uniform(0.85, 1.15)
            seq = synthetic.generate(spec["motion"], duration_s, 30.0, time_scale=ts,
                                     noise_std=rng.uniform(0.002, 0.008), seed=rng.randrange(10_000))
            out.append((spec["style"], f"synthetic/{slug}/{i}", seq))
    return out


def split_by_sequence(items, test_size: float, seed: int):
    rng = random.Random(seed)
    by: dict[str, list] = {}
    for it in items:
        by.setdefault(it[0], []).append(it)
    train, test = [], []
    for label in sorted(by):
        group = by[label][:]
        rng.shuffle(group)
        k = int(round(test_size * len(group)))
        k = min(max(k, 1 if len(group) >= 2 else 0), len(group) - 1)
        test += group[:k]
        train += group[k:]
    return train, test


def to_xy(items, window_s: float):
    xs, ys = [], []
    for label, _, seq in items:
        f = window_features(seq, window_s)
        xs.append(f)
        ys += [label] * len(f)
    return (np.vstack(xs) if xs else np.zeros((0, len(FEATURE_NAMES)))), np.asarray(ys)


def build_model(kind: str, seed: int):
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.neural_network import MLPClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    if kind == "rf":
        return RandomForestClassifier(n_estimators=200, random_state=seed)
    if kind == "mlp":
        return make_pipeline(StandardScaler(), MLPClassifier((64, 32), max_iter=2000, random_state=seed))
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=5000))


def run(items, out_dir: Path, model: str = "logreg", test_size: float = 0.25, window_s: float = 4.0, seed: int = 0,
        source: str = "unknown") -> dict:
    from joblib import dump
    from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score

    labels = sorted({it[0] for it in items})
    if len(labels) < 2:
        raise SystemExit("need at least 2 styles (classes)")
    train, test = split_by_sequence(items, test_size, seed)
    if not test:
        raise SystemExit("need at least 2 sequences per style to hold one out for testing")
    xtr, ytr = to_xy(train, window_s)
    xte, yte = to_xy(test, window_s)
    clf = build_model(model, seed).fit(xtr, ytr)
    pred = clf.predict(xte)
    cm = confusion_matrix(yte, pred, labels=labels)
    rep = classification_report(yte, pred, labels=labels, output_dict=True, zero_division=0)
    metrics = {
        "data_source": source, "model": model, "labels": labels, "window_s": window_s, "seed": seed,
        "n_sequences": {"train": len(train), "test": len(test)}, "n_windows": {"train": int(len(ytr)), "test": int(len(yte))},
        "accuracy": round(float(accuracy_score(yte, pred)), 4),
        "macro_f1": round(float(f1_score(yte, pred, labels=labels, average="macro", zero_division=0)), 4),
        "per_class": {k: {m: round(float(v[m]), 4) for m in ("precision", "recall", "f1-score", "support")}
                      for k, v in rep.items() if k in labels},
        "confusion_matrix": {"labels": labels, "rows_true_cols_pred": cm.astype(int).tolist()},
        "feature_names": FEATURE_NAMES,
        "note": ("Evaluated on held-out sequences of the given data only. Synthetic runs prove the pipeline, "
                 "not real-world accuracy.") if source != "synthetic" else
                "SYNTHETIC smoke test only (3 generated demo routines) - not a real accuracy result.",
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    (out_dir / "confusion_matrix.json").write_text(json.dumps(metrics["confusion_matrix"], indent=2), encoding="utf-8")
    w = max(len(x) for x in labels) + 2
    lines = [f"Style classifier ({model}) - data: {source}", metrics["note"], "",
             f"Sequences train/test: {len(train)}/{len(test)}  windows train/test: {len(ytr)}/{len(yte)}",
             f"Accuracy: {metrics['accuracy']:.4f}   Macro-F1: {metrics['macro_f1']:.4f}", "",
             "Confusion matrix (rows = true, cols = predicted):", " " * w + "".join(f"{x[:10]:>12}" for x in labels)]
    for lab, row in zip(labels, cm):
        lines.append(f"{lab:<{w}}" + "".join(f"{int(v):>12}" for v in row))
    lines += ["", classification_report(yte, pred, labels=labels, zero_division=0)]
    (out_dir / "report.txt").write_text("\n".join(lines), encoding="utf-8")
    dump({"model": clf, "labels": labels, "feature_names": FEATURE_NAMES, "window_s": window_s}, out_dir / "model.joblib")
    return metrics


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--data-dir", type=Path)
    src.add_argument("--aist-dir", type=Path)
    src.add_argument("--synthetic", type=int, metavar="N")
    ap.add_argument("--aist-view", type=int, default=0)
    ap.add_argument("--model", choices=["logreg", "rf", "mlp"], default="logreg")
    ap.add_argument("--test-size", type=float, default=0.25)
    ap.add_argument("--window-s", type=float, default=4.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parents[2] / "data" / "style_model")
    a = ap.parse_args(argv)
    if a.synthetic:
        items, source = make_synthetic(a.synthetic, a.seed), "synthetic"
    elif a.aist_dir:
        items, source = load_aist(a.aist_dir, a.aist_view), "aist_plus_plus"
    else:
        items, source = load_folder(a.data_dir), "folder"
    if not items:
        raise SystemExit("no sequences found")
    m = run(items, a.out_dir, a.model, a.test_size, a.window_s, a.seed, source)
    print((a.out_dir / "report.txt").read_text(encoding="utf-8"))
    return m


if __name__ == "__main__":
    main()
