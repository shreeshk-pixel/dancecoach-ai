"""IT for Phase 3B: music upload, custom weights, ghost overlay media, timeline persistence, /meta/scoring."""

import json

import numpy as np

from tests.conftest import FakeExtractor, wait_done


def _upload(c, video, music=None, **form):
    data = {"routine_id": "1", "consent_confirmed": "true", **form}
    files = {"video": ("v.mp4", open(video, "rb"), "video/mp4")}
    if music is not None:
        files["music"] = (music.name, open(music, "rb"), "audio/wav")
    return c.post("/api/v1/analysis", data=data, files=files)


def _wav(path):
    import soundfile as sf

    sr = 22050
    y = np.zeros(sr * 6, np.float32)
    for t in np.arange(0.3, 5.8, 0.6):  # 100 BPM click track
        i = int(t * sr)
        y[i:i + 800] += np.sin(2 * np.pi * 1000 * np.arange(800) / sr).astype(np.float32) * np.hanning(800).astype(np.float32)
    sf.write(str(path), y, sr)
    return path


def test_meta_scoring(client_factory):
    c, _ = client_factory(lambda: FakeExtractor())
    m = c.get("/api/v1/meta/scoring").json()
    assert set(m["default_weights"]) == {"posture", "synchronization", "body_movement", "rhythm", "balance"}
    assert len(m["metrics"]) == 5 and all(x["formula_md"] for x in m["metrics"])


def test_music_upload_weights_timeline_and_cleanup(client_factory, clip_4s, tmp_path):
    c, app = client_factory(lambda: FakeExtractor("demo-step-touch", seconds=8.0))
    r = _upload(c, clip_4s, _wav(tmp_path / "m.wav"), weights=json.dumps({"posture": 1, "rhythm": 1}))
    assert r.status_code == 202, r.text
    sid = r.json()["session_id"]
    assert wait_done(c, sid)["status"] == "done"
    res = c.get(f"/api/v1/analysis/{sid}/results").json()
    m = {x["key"]: x for x in res["scores"]["metrics"]}
    assert m["rhythm"]["available"] and m["rhythm"]["detail"]["beat_source"] == "music_upload"
    assert m["posture"]["weight"] == 0.5 and m["rhythm"]["weight"] == 0.5 and m["balance"]["weight"] == 0
    assert res["session"]["music_source"] == "upload" and res["series"]["t_s"]
    assert not any((app.state.ctx.storage.root / "tmp_uploads").iterdir())  # video AND music deleted
    assert c.get(f"/api/v1/analysis/{sid}/media/ghost_overlay").headers["content-type"] == "video/mp4"


def test_timeline_persisted_for_different_move(client_factory, clip_4s):
    # routine 1 = demo-arm-waves, fake learner does demo-squat-reach -> problem moments expected
    c, app = client_factory(lambda: FakeExtractor("demo-squat-reach", seconds=12.0))
    sid = _upload(c, clip_4s).json()["session_id"]
    assert wait_done(c, sid)["status"] == "done"
    res = c.get(f"/api/v1/analysis/{sid}/results").json()
    assert res["timeline"] and res["scores"]["overall"]["score"] < 65
    t = res["timeline"][0]
    assert {"start_s", "end_s", "peak_s", "metric", "severity", "text"} <= set(t)
    from app.db.models import Feedback

    with app.state.ctx.session_factory() as db:
        assert db.query(Feedback).filter_by(session_id=sid, kind="issue").count() == len(res["timeline"])
    rh = next(x for x in res["scores"]["metrics"] if x["key"] == "rhythm")
    assert rh["detail"]["beat_source"] == "reference_bpm"  # silent clip -> BPM fallback, no crash


def test_music_errors(client_factory, clip_4s, tmp_path):
    c, app = client_factory(lambda: FakeExtractor())
    assert _upload(c, clip_4s, music_source="upload").json()["error"]["code"] == "MUSIC_SOURCE_UNAVAILABLE"
    bad = tmp_path / "x.flac"
    bad.write_bytes(b"fLaC")
    assert _upload(c, clip_4s, bad).json()["error"]["code"] == "UNSUPPORTED_FORMAT"
    assert _upload(c, clip_4s, weights='{"style": 1}').json()["error"]["code"] == "VALIDATION_ERROR"
    assert not any((app.state.ctx.storage.root / "tmp_uploads").iterdir())
