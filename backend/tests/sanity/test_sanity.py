"""SAN-01..05 (Phase 3B: DTW + all five metrics). Values are printed (pytest -s) and recorded in the 3B report."""

import pytest

from dancecoach import synthetic
from dancecoach.config import Difficulty
from dancecoach.pipeline import analyse_poses
from dancecoach.pose_extractor import PoseExtractor
from tests.conftest import MEDIA, MODEL, requires_model, requires_real_clip

SLUGS = list(synthetic.ROUTINES)
BPM = {k: v["bpm"] for k, v in synthetic.ROUTINES.items()}


@pytest.mark.parametrize("slug", SLUGS)
def test_identical_scores_about_100(slug):
    seq = synthetic.routine_sequence(slug)
    _, overall, _, _ = analyse_poses(seq, seq, ref_bpm=BPM[slug])
    print(f"SAN-01 synthetic {slug} vs itself: {overall}")
    assert overall >= 99.0


def test_identical_with_jitter_still_high():
    ref = synthetic.routine_sequence("demo-step-touch")
    noisy = synthetic.routine_sequence("demo-step-touch", noise_std=0.003, seed=7)
    _, overall, _, _ = analyse_poses(noisy, ref)
    print(f"SAN-01b jitter 0.003: {overall}")
    assert overall >= 90.0


@pytest.mark.parametrize("slug", ["demo-step-touch", "demo-squat-reach", "demo-arm-waves"])
def test_mirrored_scores_lower(slug):
    seq = synthetic.routine_sequence(slug)
    _, same, _, _ = analyse_poses(seq, seq, ref_bpm=BPM[slug])
    _, mirrored, _, warns = analyse_poses(seq, seq, mirror=True, ref_bpm=BPM[slug])
    print(f"SAN-03 {slug}: identical={same} mirrored={mirrored} warnings={list(warns)}")
    assert mirrored <= same - 10 and "MIRRORED_SUSPECTED" in warns


@pytest.mark.parametrize("a,b", [(x, y) for x in SLUGS for y in SLUGS if x != y])
def test_different_move_scores_lower(a, b):
    pr, overall, _, _ = analyse_poses(synthetic.routine_sequence(a), synthetic.routine_sequence(b), ref_bpm=BPM[b])
    print(f"SAN-04 {a} vs {b}: overall={overall} posture={pr.score}")
    assert overall <= 65.0 and pr.score <= 65.0  # 3A limit was 85; 3B calibration is stricter


@pytest.mark.parametrize("slug", SLUGS)
@pytest.mark.parametrize("scale", [1.25, 0.8])
def test_time_stretched_still_high_after_dtw(slug, scale):
    ref = synthetic.routine_sequence(slug, duration_s=12)
    u = synthetic.routine_sequence(slug, duration_s=12 / scale, time_scale=scale)
    c = analyse_poses(u, ref, ref_bpm=BPM[slug], full=True)
    m = {x.key: x.score for x in c.metrics}
    print(f"SAN-02 {slug} x{scale}: overall={c.overall} {m}")
    assert c.overall >= 85.0 and m["posture"] >= 95 and m["synchronization"] >= 90
    assert "TEMPO_MISMATCH" in c.warnings


@pytest.mark.parametrize("slug", SLUGS)
def test_time_stretched_with_stretched_music(slug):
    """Whole video (incl. its music) sped up 1.25x: beats come from the sped-up audio."""
    from dancecoach.audio import BeatInfo, beat_grid

    ref = synthetic.routine_sequence(slug, duration_s=12)
    u = synthetic.routine_sequence(slug, duration_s=9.6, time_scale=1.25)
    bpm = BPM[slug] * 1.25
    analyse_poses(u, ref, ref_bpm=BPM[slug], full=True)
    # phase: synthetic motion is on-beat at t=0, so the stretched grid starts at 0
    c = analyse_poses(u, ref, ref_bpm=BPM[slug], beats=BeatInfo(beat_grid(bpm, 9.6, 0.0), bpm, "video_audio"), full=True)
    print(f"SAN-02b {slug} x1.25 with stretched music: overall={c.overall} rhythm={c.metrics[3].score}")
    assert c.overall >= 85.0


def test_determinism():
    s1 = synthetic.routine_sequence("demo-step-touch", noise_std=0.004, seed=3)
    r = synthetic.routine_sequence("demo-squat-reach")
    a = analyse_poses(s1, r, Difficulty.PRO, ref_bpm=90)[1]
    b = analyse_poses(s1, r, Difficulty.PRO, ref_bpm=90)[1]
    assert a == b


@requires_model
@requires_real_clip
def test_real_clip_identical_and_mirrored():
    with PoseExtractor(MODEL) as ex:
        seq = ex.extract(MEDIA / "real_8s.mp4")
    _, same, _, _ = analyse_poses(seq, seq, ref_bpm=100)
    _, mirrored, _, _ = analyse_poses(seq, seq, mirror=True, ref_bpm=100)
    _, vs_demo, _, _ = analyse_poses(seq, synthetic.routine_sequence("demo-squat-reach", duration_s=8), ref_bpm=90)
    print(f"SAN-01/03/04 real clip: identical={same} mirrored={mirrored} vs_demo_squat={vs_demo}")
    assert same >= 99.0 and mirrored < same and vs_demo < same
