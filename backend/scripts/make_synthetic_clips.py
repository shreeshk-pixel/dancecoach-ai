"""Create test clips: blank (no person), dark copy, too-short copy, trimmed real clip.

Usage (from backend/):  python scripts/make_synthetic_clips.py [--src tests/benchmark_media/oroko.mp4]
Outputs go to tests/benchmark_media/ (gitignored). Blank/short clips need no source video.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dancecoach.visualize.renderer import find_ffmpeg  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "tests" / "benchmark_media"


def write_blank(path: Path, seconds: float, fps: int = 30, size=(640, 480), value: int = 128) -> Path:
    """Uniform grey frames with a moving rectangle (motion but no person)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    for i in range(int(seconds * fps)):
        f = np.full((size[1], size[0], 3), value, np.uint8)
        cv2.rectangle(f, (20 + i * 3 % 500, 200), (80 + i * 3 % 500, 260), (value // 2,) * 3, -1)
        vw.write(f)
    vw.release()
    return path


def darken(src: Path, dst: Path, factor: float) -> Path:
    """Multiply every pixel by ``factor`` (simulated low light)."""
    cap = cv2.VideoCapture(str(src))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    w, h = int(cap.get(3)), int(cap.get(4))
    vw = cv2.VideoWriter(str(dst), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    while True:
        ok, f = cap.read()
        if not ok:
            break
        vw.write(np.clip(f.astype(np.float32) * factor, 0, 255).astype(np.uint8))
    cap.release()
    vw.release()
    return dst


def trim(src: Path, dst: Path, start: float, seconds: float) -> Path:
    """Re-encode a segment with ffmpeg (H.264)."""
    import subprocess

    exe = find_ffmpeg()
    subprocess.run([exe, "-y", "-v", "error", "-ss", str(start), "-t", str(seconds), "-i", str(src), "-an",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", str(dst)], check=True)
    return dst


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=OUT / "oroko.mp4")
    a = ap.parse_args()
    write_blank(OUT / "blank_5s.mp4", 5)
    write_blank(OUT / "short_1s.mp4", 1)
    if a.src.exists():
        trim(a.src, OUT / "real_8s.mp4", 5, 8)
        darken(OUT / "real_8s.mp4", OUT / "real_8s_dark.mp4", 0.12)
    print("written to", OUT)


if __name__ == "__main__":
    main()
