"""Phase 3B unit tests: DTW (UT-DTW-01..04), metrics (UT-MET-SYN/BODY/RHY/BAL), bounds, weights,
difficulty ordering, audio-less rhythm fallback, audio beat tracking, timeline, ghost overlay."""

import json
import subprocess

import cv2
import numpy as np
import pytest

from dancecoach import synthetic
from dancecoach.aligner import align
from dancecoach.audio import BeatInfo, beat_grid, beats_from_audio, decode_audio, load_beats
from dancecoach.config import DEFAULT_WEIGHTS, TOLERANCES, Difficulty, ScoringConfig, normalise_weights, ramp
from dancecoach.metrics.balance import balance_score
from dancecoach.metrics.body_movement import body_movement_score
from dancecoach.metrics.rhythm import rhythm_score
from dancecoach.metrics.synchronization import synchronization_score
from dancecoach.pipeline import PipelineSettings, analyse_poses
from dancecoach.preprocess import preprocess
from dancecoach.visualize.renderer import find_ffmpeg, render_ghost_overlay

TOL = TOLERANCES[Difficulty.INTERMEDIATE]
BPM = {k: v["bpm"] for k, v in synthetic.ROUTINES.items()}


def P(slug, **kw):
    return preprocess(synthetic.routine_sequence(slug, **kw))


# ---------- DTW ----------
@pytest.mark.parametrize("method", ["exact", "fastdtw"])
def test_dtw_identical_is_diagonal(method):
    a = P("demo-step-touch", duration_s=6)
    al = align(a.xyz, a.xyz, a.fps, method)
    assert al.normalized_distance == pytest.approx(0.0, abs=1e-9)
    assert np.array_equal(al.ref_index, np.arange(a.frame_count)) and al.max_abs_lag_s == 0.0


@pytest.mark.parametrize("method", ["exact", "fastdtw"])
def test_dtw_path_monotone_and_complete(method):
    u, r = P("demo-arm-waves", duration_s=5), P("demo-arm-waves", duration_s=6)
    al = align(u.xyz, r.xyz, u.fps, method)
    d = np.diff(al.path, axis=0)
    assert tuple(al.path[0]) == (0, 0) and tuple(al.path[-1]) == (u.frame_count - 1, r.frame_count - 1)
    assert (d >= 0).all() and (d.sum(axis=1) >= 1).all() and (d <= 1).all()


def test_dtw_recovers_known_time_shift():
    ref = synthetic.routine_sequence("demo-squat-reach", duration_s=10)
    late = synthetic.routine_sequence("demo-squat-reach", duration_s=10)
    k = 6  # learner 6 frames (0.4 s at 15 fps) late in the middle section
    u, r = preprocess(late), preprocess(ref)
    u.xyz = np.concatenate([np.repeat(u.xyz[:1], k, 0), u.xyz[:-k]])
    al = align(u.xyz, r.xyz, u.fps)
    mid = slice(30, u.frame_count - 30)
    assert np.median(al.lag_s[mid]) == pytest.approx(k / u.fps, abs=1.5 / u.fps)


@pytest.mark.parametrize("scale", [1.25, 0.8])
def test_dtw_time_stretch_local_lag_small(scale):
    r = P("demo-step-touch", duration_s=12)
    u = P("demo-step-touch", duration_s=12 / scale, time_scale=scale)
    al = align(u.xyz, r.xyz, u.fps)
    assert al.median_abs_lag_s < 0.1 and al.tempo_ratio == pytest.approx(1 / scale, rel=0.02)


def test_dtw_band_respected():
    u, r = P("demo-arm-waves", duration_s=8), P("demo-squat-reach", duration_s=8)
    al = align(u.xyz, r.xyz, u.fps, window_frac=0.05, min_window_s=0.5)
    centre = al.path[:, 0] * (r.frame_count - 1) / (u.frame_count - 1)
    assert np.all(np.abs(al.path[:, 1] - centre) <= al.band_radius + 1)
    assert 0.0 <= al.band_hit_ratio <= 1.0


def test_fastdtw_close_to_exact_on_easy_case():
    u, r = P("demo-arm-waves", duration_s=6, noise_std=0.002, seed=1), P("demo-arm-waves", duration_s=6)
    e, f = align(u.xyz, r.xyz, u.fps, "exact"), align(u.xyz, r.xyz, u.fps, "fastdtw")
    assert f.normalized_distance <= e.normalized_distance * 1.5 + 1e-3


# ---------- metrics ----------
def test_sync_shift_lowers_lag_component():
    r = P("demo-squat-reach", duration_s=10)
    u = P("demo-squat-reach", duration_s=10)
    s0 = synchronization_score(align(u.xyz, r.xyz, u.fps), TOL).score
    u.xyz = np.concatenate([np.repeat(u.xyz[:1], 9, 0), u.xyz[:-9]])
    s1 = synchronization_score(align(u.xyz, r.xyz, u.fps), TOL).score
    assert s0 == 100.0 and s1 < s0


def test_body_movement_identical_100_different_lower():
    r = P("demo-step-touch", duration_s=8)
    assert body_movement_score(r.xyz, r.xyz, align(r.xyz, r.xyz, r.fps), TOL).score == 100.0
    u = P("demo-squat-reach", duration_s=8)
    assert body_movement_score(u.xyz, r.xyz, align(u.xyz, r.xyz, u.fps), TOL).score < 60


def test_balance_lateral_oscillation_lowers_score():
    r = P("demo-squat-reach", duration_s=8)
    al = align(r.xyz, r.xyz, r.fps)
    base = balance_score(r, r, al, TOL).score
    u = P("demo-squat-reach", duration_s=8)
    t = np.arange(u.frame_count) / u.fps
    u.hip_path = u.hip_path + np.stack([0.5 * np.sin(2 * np.pi * 1.5 * t), 0 * t], 1)
    assert base == 100.0 and balance_score(u, r, al, TOL).score < base


def test_balance_extra_lean_lowers_score():
    r = P("demo-arm-waves", duration_s=6)
    u = preprocess(synthetic.generate(lambda t: {**synthetic.ROUTINES["demo-arm-waves"]["motion"](t), "lean": 20.0}, 6))
    assert balance_score(u, r, align(u.xyz, r.xyz, u.fps), TOL).score < 90


def test_rhythm_on_beat_beats_off_beat():
    u = P("demo-arm-waves", duration_s=12)
    from dancecoach.metrics.rhythm import velocity_peaks

    pk = velocity_peaks(u, 0.6)
    on = BeatInfo(pk.copy(), 100.0, "music_upload")
    off = BeatInfo(pk + 0.3, 100.0, "music_upload")
    s_on = rhythm_score(u, on, None, TOL)[0].score
    s_off = rhythm_score(u, off, None, TOL)[0].score
    assert s_on > s_off and s_on >= 90


def test_rhythm_fallback_without_audio():
    u = P("demo-step-touch", duration_s=8)
    m, arr = rhythm_score(u, None, 110.0, TOL, ref=u)
    assert m.available and m.detail["beat_source"] == "reference_bpm" and "note" in m.detail and arr["beats_s"]
    m2, _ = rhythm_score(u, None, None, TOL)
    assert not m2.available and m2.reason_code == "NO_MUSIC" and m2.score is None


def test_silent_or_missing_audio_returns_none(tmp_path):
    assert beats_from_audio(None, "video_audio") is None
    assert beats_from_audio(np.zeros(22050 * 3, np.float32), "video_audio") is None
    vid = tmp_path / "v.mp4"
    vw = cv2.VideoWriter(str(vid), cv2.VideoWriter_fourcc(*"mp4v"), 15, (64, 64))
    for _ in range(30):
        vw.write(np.zeros((64, 64, 3), np.uint8))
    vw.release()
    assert decode_audio(vid) is None  # no audio stream -> None, not an exception
    b, w = load_beats(None, vid)
    assert b is None and w == []
    bad = tmp_path / "m.mp3"
    bad.write_bytes(b"not audio")
    b, w = load_beats(bad, vid)
    assert b is None and w == ["MUSIC_UNREADABLE"]


def _click_track(path, bpm=120.0, seconds=8.0, sr=22050):
    import soundfile as sf

    y = np.zeros(int(sr * seconds), np.float32)
    for t in beat_grid(bpm, seconds - 0.1, 0.5):
        i = int(t * sr)
        y[i:i + 800] += (np.sin(2 * np.pi * 1000 * np.arange(800) / sr) * np.hanning(800)).astype(np.float32)
    sf.write(str(path), y, sr)
    return path


def test_librosa_beats_from_click_track(tmp_path):
    b, w = load_beats(_click_track(tmp_path / "c.wav"), None)
    assert b is not None and w == [] and b.source == "music_upload"
    assert b.bpm == pytest.approx(120.0, rel=0.05)
    assert np.median(np.diff(b.beats_s)) == pytest.approx(0.5, abs=0.03)


@pytest.mark.skipif(find_ffmpeg() is None, reason="ffmpeg missing")
def test_beats_from_video_audio_track(tmp_path):
    wav = _click_track(tmp_path / "c.wav")
    vid = tmp_path / "silent.mp4"
    vw = cv2.VideoWriter(str(vid), cv2.VideoWriter_fourcc(*"mp4v"), 15, (64, 64))
    for _ in range(120):
        vw.write(np.zeros((64, 64, 3), np.uint8))
    vw.release()
    out = tmp_path / "withaudio.mp4"
    subprocess.run([find_ffmpeg(), "-y", "-v", "error", "-i", str(vid), "-i", str(wav), "-c:v", "copy", "-c:a", "aac",
                    "-shortest", str(out)], check=True)
    b, _ = load_beats(None, out)
    assert b is not None and b.source == "video_audio" and b.bpm == pytest.approx(120.0, rel=0.05)


# ---------- bounds, weights, difficulty ----------
@pytest.mark.parametrize("seed", range(8))
def test_all_scores_bounded_random_noise(seed):
    rng = np.random.default_rng(seed)
    slugs = list(synthetic.ROUTINES)
    u = synthetic.routine_sequence(slugs[seed % 3], duration_s=float(rng.uniform(4, 12)), noise_std=float(rng.uniform(0, 0.03)), seed=seed)  # noqa: E501
    r = synthetic.routine_sequence(slugs[(seed + 1) % 3], duration_s=float(rng.uniform(4, 12)))
    c = analyse_poses(u, r, list(Difficulty)[seed % 3], ref_bpm=100.0, full=True)
    assert 0 <= c.overall <= 100
    assert all(m.score is None or 0 <= m.score <= 100 for m in c.metrics)
    assert sum(m.weight for m in c.metrics) == pytest.approx(1.0, abs=1e-5)


def test_custom_weights_normalised_and_applied():
    w = normalise_weights({"posture": 2, "balance": 2})
    assert w["posture"] == pytest.approx(0.5) and w["rhythm"] == 0 and sum(w.values()) == pytest.approx(1)
    for bad in ({"style": 1}, {"posture": -1}, {"posture": 0}):
        with pytest.raises(ValueError):
            normalise_weights(bad)
    assert normalise_weights(None) == DEFAULT_WEIGHTS
    u, r = synthetic.routine_sequence("demo-step-touch"), synthetic.routine_sequence("demo-arm-waves")
    only_post = PipelineSettings(scoring=ScoringConfig(weights=normalise_weights({"posture": 1})))
    pr, ov, ms, _ = analyse_poses(u, r, settings=only_post, ref_bpm=100)
    assert ov == pytest.approx(pr.score, abs=0.01)


@pytest.mark.parametrize("pair", [("demo-step-touch", "demo-arm-waves"), ("demo-squat-reach", "demo-step-touch")])
def test_difficulty_ordering_all_metrics(pair):
    u, r = synthetic.routine_sequence(pair[0], noise_std=0.005, seed=2), synthetic.routine_sequence(pair[1])
    res = {d: analyse_poses(u, r, d, ref_bpm=110, full=True) for d in Difficulty}
    b, i, p = (res[d] for d in (Difficulty.BEGINNER, Difficulty.INTERMEDIATE, Difficulty.PRO))
    assert b.overall >= i.overall >= p.overall
    for k in range(5):
        assert b.metrics[k].score >= i.metrics[k].score - 1e-6 >= p.metrics[k].score - 2e-6, b.metrics[k].key


def test_ramp():
    assert list(ramp(np.array([0, 1, 2, 3]), 1, 3)) == [1, 1, 0.5, 0]


# ---------- timeline ----------
def test_problem_moments_find_injected_error():
    ref = synthetic.routine_sequence("demo-step-touch", duration_s=10)
    base = synthetic.ROUTINES["demo-step-touch"]["motion"]
    bad = synthetic.generate(lambda t: {**base(t), "l_el": 150.0} if 4.0 <= t <= 6.0 else base(t), 10)
    c = analyse_poses(bad, ref, ref_bpm=110, full=True)
    top = c.timeline[0]
    assert top["metric"] == "posture" and "elbow" in top["joint"] and top["severity"] == "major"
    assert 3.5 <= top["peak_s"] <= 6.5 and top["start_s"] <= top["peak_s"] <= top["end_s"]
    assert {"start_s", "end_s", "peak_s", "worst_joint", "error_deg", "metric", "severity", "text"} <= set(top)
    assert json.dumps(c.timeline)  # JSON serialisable


def test_identical_has_no_problem_moments():
    s = synthetic.routine_sequence("demo-arm-waves", duration_s=8)
    assert analyse_poses(s, s, ref_bpm=100, full=True).timeline == []


# ---------- ghost overlay ----------
def test_render_ghost_overlay(tmp_path):
    n = preprocess(synthetic.routine_sequence("demo-arm-waves", duration_s=2.0))
    sev = np.zeros((n.frame_count, 9), int)
    sev[:, 3] = 2
    info = render_ghost_overlay(tmp_path / "g.mp4", n.xyz, n.valid, n.xyz * 1.1, n.valid, sev, n.fps)
    cap = cv2.VideoCapture(str(tmp_path / "g.mp4"))
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    ok, f = cap.read()
    cap.release()
    assert ok and frames == n.frame_count == info["frames"] and f.shape[:2] == (info["height"], info["width"])
    assert info["codec"] in ("h264", "mpeg4")
    # teal-ish ghost pixels present (G and B high, R low in BGR) and no raw camera content
    teal = (f[:, :, 0] > 90) & (f[:, :, 1] > 90) & (f[:, :, 2] < 120)
    assert teal.sum() > 50
