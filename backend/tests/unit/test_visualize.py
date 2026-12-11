"""UT-VIS-01/02: colours by band and a decodable side-by-side video with no camera pixels."""

import cv2
import numpy as np

from dancecoach import synthetic
from dancecoach.preprocess import preprocess
from dancecoach.visualize.draw import SEVERITY_BGR, colour_for_deviation
from dancecoach.visualize.renderer import render_side_by_side


def test_colour_by_deviation():
    assert colour_for_deviation(5, 15, 30) == SEVERITY_BGR[0]
    assert colour_for_deviation(20, 15, 30) == SEVERITY_BGR[1]
    assert colour_for_deviation(45, 15, 30) == SEVERITY_BGR[2]
    assert colour_for_deviation(float("nan"), 15, 30) == SEVERITY_BGR[-1]


def test_render_side_by_side(tmp_path):
    n = preprocess(synthetic.routine_sequence("demo-arm-waves", duration_s=2.0))
    sev = np.zeros((n.frame_count, 9), int)
    sev[:, 3] = 2
    info = render_side_by_side(tmp_path / "sbs.mp4", n.xyz, n.valid, n.xyz, n.valid, sev, n.fps)
    cap = cv2.VideoCapture(str(tmp_path / "sbs.mp4"))
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    ok, f = cap.read()
    cap.release()
    assert ok and frames == n.frame_count == info["frames"]
    assert f.shape[1] == info["width"] and f.shape[0] == info["height"]
    assert info["codec"] in ("h264", "mpeg4")
