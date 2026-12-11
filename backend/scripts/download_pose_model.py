"""Download the official MediaPipe PoseLandmarker model once into ../models/.

Usage (from backend/):  python scripts/download_pose_model.py [--variant lite|full|heavy]
This is the only network call the pipeline needs; no user data is sent.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings  # noqa: E402
from dancecoach.pose_extractor import download_model  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="lite", choices=["lite", "full", "heavy"])
    a = ap.parse_args()
    print(download_model(get_settings().models_dir, a.variant))
