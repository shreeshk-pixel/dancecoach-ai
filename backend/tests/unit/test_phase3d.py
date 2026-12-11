"""Phase 3D unit tests: mistake classifier, live scorer, badges, style-classifier training script."""

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from app.services.badges_service import BADGES, compute_badges
from dancecoach import synthetic
from dancecoach.config import Difficulty
from dancecoach.live import LiveScorer, live_cue, parse_landmarks
from dancecoach.pipeline import analyse_poses
from dancecoach.pose_types import PoseSequence

R = synthetic.ROUTINES
SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _mod(slug, f, seconds=12.0):
    m = R[slug]["motion"]
    return synthetic.generate(lambda t: f(t, m(t)), seconds, 30.0)


def _codes(user, ref, slug, **kw):
    c = analyse_poses(user, ref, ref_bpm=R[slug]["bpm"], full=True, **kw)
    return {i["code"]: i for i in c.mistakes["items"]}, c


# ---------------------------------------------------------------- mistakes
@pytest.mark.parametrize("slug", list(R))
def test_identical_has_no_mistakes(slug):
    s = synthetic.routine_sequence(slug)
    codes, c = _codes(s, s, slug)
    assert codes == {} and c.mistakes["version"] == "mk-1"


def test_bent_elbows_tag_arm_under_extension():
    ref = synthetic.routine_sequence("demo-arm-waves")
    user = _mod("demo-arm-waves", lambda t, p: {**p, "l_el": p["l_el"] + 45, "r_el": p["r_el"] + 45})
    codes, _ = _codes(user, ref, "demo-arm-waves")
    it = codes["arm_under_extension"]
    assert it["severity"] == "major" and 0 < it["confidence"] <= 1 and it["count"] >= 1
    assert set(it["joints"]) <= {"left_elbow", "right_elbow"} and it["evidence"]["mean_signed_excess_deg"] < 0
    assert it["episodes"] and it["episodes"][0]["end_s"] > it["episodes"][0]["start_s"]


def test_low_arms_tag_elbow_drop():
    ref = synthetic.routine_sequence("demo-arm-waves")
    user = _mod("demo-arm-waves", lambda t, p: {**p, "l_sh": p["l_sh"] - 40, "r_sh": p["r_sh"] - 40})
    assert "elbow_drop" in _codes(user, ref, "demo-arm-waves")[0]


def test_shallow_knees_tag_shallow_bend_and_stiffness():
    ref = synthetic.routine_sequence("demo-squat-reach")
    user = _mod("demo-squat-reach", lambda t, p: {**p, "l_kn": 5 + (p["l_kn"] - 5) * 0.3, "r_kn": 5 + (p["r_kn"] - 5) * 0.3})
    codes, _ = _codes(user, ref, "demo-squat-reach")
    assert "shallow_bend" in codes and "knee_stiffness" in codes
    assert codes["knee_stiffness"]["evidence"]["rom_ratio"] < 0.5


def test_extra_lean_tags_torso_lean():
    ref = synthetic.routine_sequence("demo-squat-reach")
    user = _mod("demo-squat-reach", lambda t, p: {**p, "lean": p["lean"] + 25})
    assert "torso_lean" in _codes(user, ref, "demo-squat-reach")[0]


def test_big_sway_tags_hip_sway():
    ref = synthetic.routine_sequence("demo-step-touch")
    user = _mod("demo-step-touch", lambda t, p: {**p, "cx": 0.5 + 0.2 * np.sin(np.pi * t)})
    assert "hip_sway" in _codes(user, ref, "demo-step-touch")[0]


def test_delayed_learner_tags_timing_lag():
    ref = synthetic.routine_sequence("demo-arm-waves")
    lm = np.concatenate([np.repeat(ref.landmarks[:1], 9, 0), ref.landmarks[:-9]])
    codes, _ = _codes(PoseSequence(lm, 30.0, ref.width, ref.height, len(lm)), ref, "demo-arm-waves")
    assert "timing_lag" in codes and codes["timing_lag"]["evidence"]["mean_lag_ms"] > 0
    assert "tempo_rush" not in codes


def test_faster_learner_tags_tempo_rush():
    ref = synthetic.routine_sequence("demo-step-touch")
    fast = synthetic.generate(R["demo-step-touch"]["motion"], 12 / 1.4, 30.0, time_scale=1.4)
    codes, _ = _codes(fast, ref, "demo-step-touch")
    assert "tempo_rush" in codes and codes["tempo_rush"]["evidence"]["tempo_ratio"] < 0.85


def test_mirrored_tags_mirrored_orientation_and_sorted():
    s = synthetic.routine_sequence("demo-squat-reach")
    codes, c = _codes(s, s, "demo-squat-reach", mirror=True)
    assert "mirrored_orientation" in codes
    ranks = [{"major": 3, "moderate": 2, "minor": 1}[i["severity"]] for i in c.mistakes["items"]]
    assert ranks == sorted(ranks, reverse=True)
    assert sum(c.mistakes["counts_by_category"].values()) == len(c.mistakes["items"])


def test_off_beat_rhythm_rule_uses_rhythm_arrays():
    from dancecoach.config import DIFFICULTY_BANDS, TOLERANCES
    from dancecoach.mistakes import classify_mistakes

    z = np.zeros((60, 9))
    out = classify_mistakes(z, z, np.zeros(60), 1.0, 15.0, DIFFICULTY_BANDS[Difficulty.INTERMEDIATE],
                            TOLERANCES[Difficulty.INTERMEDIATE], {"rhythm": {"peak_precision": 0.2}}, {"rhythm": 30.0},
                            {"beats_s": [0.0, 0.5, 1.0, 1.5], "peaks_s": [0.25, 0.75, 1.0]})
    it = {i["code"]: i for i in out["items"]}["off_beat_rhythm"]
    assert it["evidence"]["off_beat_peaks"] == 2 and it["severity"] == "major" and it["count"] == 2


# ---------------------------------------------------------------- live scorer
def test_live_scorer_self_is_100_and_bounded():
    ref = synthetic.routine_sequence("demo-arm-waves")
    sc = LiveScorer(ref, Difficulty.INTERMEDIATE)
    for i in range(0, 90, 3):
        out = sc.score(ref.landmarks[i], t_ms=i * 1000 / 30, width=ref.width, height=ref.height)
        assert out["live_posture_score"] == pytest.approx(100.0, abs=0.5)
        assert 0 <= out["smoothed_score"] <= 100 and out["cue"].startswith("Looking good")


def test_live_scorer_flags_bent_elbow_with_cue():
    ref = synthetic.routine_sequence("demo-arm-waves")
    user = _mod("demo-arm-waves", lambda t, p: {**p, "r_el": p["r_el"] + 70}, seconds=4)
    sc = LiveScorer(ref, Difficulty.PRO)
    out = sc.score(user.landmarks[30], t_ms=1000, width=ref.width, height=ref.height)
    assert 0 <= out["live_posture_score"] < 100 and out["worst_joint"] == "right_elbow"
    assert out["signed_error_deg"] < 0 and "too bent" in out["cue"] and out["error_deg"] > 15


def test_live_scorer_no_person_and_parse_errors():
    ref = synthetic.routine_sequence("demo-arm-waves")
    lm = ref.landmarks[0].copy()
    lm[:, 3] = 0.0
    out = LiveScorer(ref).score(lm, 0)
    assert out["live_posture_score"] is None and "frame" in out["cue"]
    with pytest.raises(ValueError):
        parse_landmarks([[0.1, 0.2]] * 10)
    with pytest.raises(ValueError):
        parse_landmarks([[float("nan"), 0.2, 0, 1]] * 33)
    assert parse_landmarks([[0.5, 0.5]] * 33).shape == (33, 4)
    from dancecoach.config import DIFFICULTY_BANDS

    assert "Torso" in live_cue("spine", 20, DIFFICULTY_BANDS[Difficulty.BEGINNER])


# ---------------------------------------------------------------- badges
def _s(i, overall=70.0, diff="intermediate", **m):
    base = {"posture": 70.0, "synchronization": 70.0, "body_movement": 70.0, "rhythm": 70.0, "balance": 70.0}
    return {"session_id": f"s{i}", "at": f"2026-12-{i + 1:02d}T10:00:00Z", "overall": overall, "difficulty": diff,
            "metrics": {**base, **m}}


def test_badges_empty_history_all_locked():
    b = compute_badges([], [])
    assert b["earned"] == [] and len(b["locked"]) == len(BADGES) == 8 and b["total"] == 8


def test_badges_earned_from_real_history_and_streaks():
    d0 = date(2026, 12, 1)
    done = [_s(0), _s(1, rhythm=86.0), _s(2, overall=88.0, posture=91.0, balance=85.0), _s(3, diff="pro")]
    days = [d0, d0 + timedelta(days=1), d0 + timedelta(days=2), d0 + timedelta(days=5)]
    b = compute_badges(done, days)
    earned = {x["key"]: x for x in b["earned"]}
    assert set(earned) == {"first_step", "streak_3", "rhythm_master", "posture_pro", "balanced_dancer", "all_rounder",
                           "pro_challenger"}
    assert earned["first_step"]["session_id"] == "s0" and earned["streak_3"]["session_id"] == "s2"
    assert earned["rhythm_master"]["session_id"] == "s1" and earned["pro_challenger"]["session_id"] == "s3"
    locked = {x["key"]: x for x in b["locked"]}
    assert set(locked) == {"streak_7"} and locked["streak_7"]["progress"] == 3 and locked["streak_7"]["progress_pct"] == 42.9


def test_badges_unavailable_metric_never_counts():
    b = compute_badges([_s(0, rhythm=None)], [date(2026, 12, 1)])
    assert "rhythm_master" in {x["key"] for x in b["locked"]}


# ---------------------------------------------------------------- style classifier script
def _script():
    sys.path.insert(0, str(SCRIPTS))
    import train_style_classifier as t

    return t


def test_style_classifier_synthetic_end_to_end(tmp_path):
    t = _script()
    m = t.main(["--synthetic", "4", "--window-s", "3", "--out-dir", str(tmp_path / "out")])
    cm = np.array(m["confusion_matrix"]["rows_true_cols_pred"])
    assert cm.shape == (3, 3) and cm.sum() == m["n_windows"]["test"] > 0
    assert 0 <= m["accuracy"] <= 1 and m["data_source"] == "synthetic" and "SYNTHETIC" in m["note"]
    for f in ("metrics.json", "confusion_matrix.json", "report.txt", "model.joblib"):
        assert (tmp_path / "out" / f).exists()
    assert json.loads((tmp_path / "out" / "confusion_matrix.json").read_text())["labels"] == m["labels"]
    assert len(t.FEATURE_NAMES) == 52


def test_style_classifier_folder_mode_and_no_sequence_leak(tmp_path):
    t = _script()
    for slug, spec in list(R.items())[:2]:
        for i in range(3):
            synthetic.generate(spec["motion"], 6.0, 30.0, noise_std=0.004, seed=i).save_json(
                tmp_path / "data" / spec["style"] / f"{i}.json")
    items = t.load_folder(tmp_path / "data")
    train, test = t.split_by_sequence(items, 0.34, 0)
    assert not {x[1] for x in train} & {x[1] for x in test} and len(test) == 2
    m = t.main(["--data-dir", str(tmp_path / "data"), "--model", "rf", "--out-dir", str(tmp_path / "o")])
    assert m["data_source"] == "folder" and np.array(m["confusion_matrix"]["rows_true_cols_pred"]).shape == (2, 2)


def test_coco17_converter_maps_keypoints():
    t = _script()
    kp = np.zeros((2, 17, 3))
    kp[:, 5] = [960, 540, 0.9]
    out = t.coco17_to_mp33(kp, 1920, 1080)
    assert out.shape == (2, 33, 4) and out[0, 11, 0] == 0.5 and out[0, 11, 3] == pytest.approx(0.9)
    assert out[0, 29, 3] == 0.0
