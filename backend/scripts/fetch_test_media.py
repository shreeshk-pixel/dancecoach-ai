"""Download the CC BY-SA 4.0 benchmark clip used for real-video tests and benchmarks.

Source: Wikimedia Commons, "File:Oroko Traditional Dancer.webm" by User:Adesolive,
licence CC BY-SA 4.0 (https://commons.wikimedia.org/wiki/File:Oroko_Traditional_Dancer.webm).
The file is stored in tests/benchmark_media/ (gitignored) and is never uploaded anywhere.
"""

from __future__ import annotations

import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dancecoach.visualize.renderer import find_ffmpeg  # noqa: E402

URL = "https://upload.wikimedia.org/wikipedia/commons/1/1b/Oroko_Traditional_Dancer.webm"
OUT = Path(__file__).resolve().parents[1] / "tests" / "benchmark_media"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    webm = OUT / "oroko.webm"
    if not webm.exists():
        req = urllib.request.Request(URL, headers={"User-Agent": "DanceCoachAI-student-project/0.1"})
        with urllib.request.urlopen(req) as r, open(webm, "wb") as f:  # noqa: S310
            f.write(r.read())
    mp4 = OUT / "oroko.mp4"
    if not mp4.exists():
        subprocess.run([find_ffmpeg(), "-y", "-v", "error", "-i", str(webm), "-an", "-c:v", "libx264",
                        "-pix_fmt", "yuv420p", "-preset", "veryfast", str(mp4)], check=True)
    print("ok:", mp4)


if __name__ == "__main__":
    main()
