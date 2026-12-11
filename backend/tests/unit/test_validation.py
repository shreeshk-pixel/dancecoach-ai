"""UT-VAL-01..06 and SEC-02 (spoofed upload)."""

import numpy as np
import pytest

from dancecoach.errors import PipelineError
from dancecoach.validation import (check_duration, decide_light_and_person, median_luma, probe,
                                   sniff_container, validate_light_and_person)
from tests.conftest import write_clip


def test_sniff_by_content_not_extension(tmp_path, clip_4s):
    assert sniff_container(clip_4s) == "mp4"
    fake = tmp_path / "evil.mp4"
    fake.write_bytes(b"MZ\x90\x00" + b"\x00" * 100)  # executable header renamed .mp4
    assert sniff_container(fake) is None
    txt = tmp_path / "notes.mp4"
    txt.write_text("hello world, not a video")
    assert sniff_container(txt) is None
    mkv = tmp_path / "a.webm"
    mkv.write_bytes(b"\x1a\x45\xdf\xa3" + b"\x00" * 10 + b"matroska" + b"\x00" * 40)
    assert sniff_container(mkv) == "matroska"


def test_probe_and_duration_limits(tmp_path):
    short = write_clip(tmp_path / "s.mp4", 1)
    p = probe(short)
    assert p.fps == pytest.approx(30, abs=0.5) and p.frame_count == 30
    with pytest.raises(PipelineError) as e:
        check_duration(p, 3, 120)
    assert e.value.code == "VIDEO_TOO_SHORT" and e.value.details["duration_s"] == pytest.approx(1.0, abs=0.05)
    with pytest.raises(PipelineError) as e2:
        check_duration(p, 0.1, 0.5)
    assert e2.value.code == "VIDEO_TOO_LONG"
    check_duration(probe(write_clip(tmp_path / "ok.mp4", 4)), 3, 120)


def test_corrupt_file_unreadable(tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 500)
    with pytest.raises(PipelineError) as e:
        probe(bad)
    assert e.value.code == "VIDEO_UNREADABLE"


def test_brightness_measured(tmp_path):
    dark = [np.full((20, 20, 3), 20, np.uint8)] * 3
    bright = [np.full((20, 20, 3), 200, np.uint8)] * 3
    assert median_luma(dark) == pytest.approx(20, abs=1)
    assert median_luma(bright) == pytest.approx(200, abs=1)


@pytest.mark.parametrize("luma,ratio,expect_err,expect_warn", [
    (20, 0.1, "LOW_LIGHT", []),
    (150, 0.1, "NO_PERSON_DETECTED", []),
    (20, 0.9, None, ["LOW_LIGHT"]),
    (150, 0.9, None, []),
])
def test_decision_table(luma, ratio, expect_err, expect_warn):
    d = decide_light_and_person(luma, ratio, 0.5, 40, 60)
    assert d.error_code == expect_err and d.warnings == expect_warn


def test_blank_video_no_person_and_dark_low_light(tmp_path):
    grey = write_clip(tmp_path / "grey.mp4", 4, value=128)
    with pytest.raises(PipelineError) as e:
        validate_light_and_person(grey, lambda fr: [False] * len(fr), 10, 0.5, 40, 60)
    assert e.value.code == "NO_PERSON_DETECTED" and e.value.details["frames_with_person"] == 0
    dark = write_clip(tmp_path / "dark.mp4", 4, value=10)
    with pytest.raises(PipelineError) as e2:
        validate_light_and_person(dark, lambda fr: [False] * len(fr), 10, 0.5, 40, 60)
    assert e2.value.code == "LOW_LIGHT"
