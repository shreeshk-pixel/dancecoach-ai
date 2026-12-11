"""PERF-01: measure processing speed on THIS machine with a real video.

Usage (from backend/):  python scripts/benchmark.py [--video tests/benchmark_media/oroko.mp4] [--runs 2]
Phase 3B: the timed pipeline includes audio beat tracking (librosa), DTW alignment, all five
metrics, the problem-moments timeline and BOTH skeleton videos (side-by-side + ghost overlay).
Use --video tests/benchmark_media/oroko.webm to include beat tracking from a real audio track.
Reports pose-extraction FPS (frames processed / second), end-to-end pipeline time and
seconds of processing per minute of video, plus CPU model and OS so numbers are labelled.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings  # noqa: E402
from dancecoach import synthetic  # noqa: E402
from dancecoach.config import Difficulty  # noqa: E402
from dancecoach.pipeline import PipelineSettings, run_analysis  # noqa: E402
from dancecoach.pose_extractor import PoseExtractor  # noqa: E402
from dancecoach.validation import probe  # noqa: E402


def cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", type=Path, default=Path(__file__).resolve().parents[1] / "tests/benchmark_media/oroko.mp4")
    ap.add_argument("--runs", type=int, default=2)
    a = ap.parse_args()
    s = get_settings()
    p = probe(a.video)
    ref = synthetic.routine_sequence("demo-step-touch", duration_s=12)
    rows = []
    for i in range(a.runs):
        with PoseExtractor(s.pose_model_path, max_fps=s.max_extract_fps) as ex, tempfile.TemporaryDirectory() as td:
            t0 = time.perf_counter()
            out = run_analysis(a.video, ref, Path(td), Difficulty.INTERMEDIATE, ex,
                               PipelineSettings(validation_sample_frames=30), ref_bpm=110.0)
            total = time.perf_counter() - t0
        ext = out.timings_s["pose_extraction"]
        step = max(1, round(p.fps / s.max_extract_fps)) if p.fps > s.max_extract_fps * 1.05 else 1
        n_proc = int(round(p.frame_count / step))
        rows.append({"run": i + 1, "total_s": total, "extract_s": ext, "extract_fps": n_proc / ext,
                     "timings": out.timings_s})
    res = {
        "machine": f"box CPU: {cpu_model()} ({os.cpu_count()} logical cores), {platform.system()} {platform.release()}",
        "python": platform.python_version(), "pose_model": s.pose_model_path.name,
        "video": {"file": a.video.name, "duration_s": round(p.duration_s, 2), "fps": round(p.fps, 2),
                  "frames": p.frame_count, "size": f"{p.width}x{p.height}"},
        "runs": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items() if k != "timings"} |
                 {"stage_s": {k: round(v, 3) for k, v in r["timings"].items()}} for r in rows],
        "rhythm_beat_source": (next((m.detail or {}).get("beat_source") for m in out.metrics if m.key == "rhythm")),
        "median_extract_fps": round(statistics.median(r["extract_fps"] for r in rows), 1),
        "median_total_s": round(statistics.median(r["total_s"] for r in rows), 2),
        "seconds_per_minute_of_video": round(statistics.median(r["total_s"] for r in rows) / p.duration_s * 60, 1),
    }
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
