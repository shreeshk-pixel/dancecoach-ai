"""IT for Phase 3D: live WebSocket scoring, badges endpoint, mistakes in results."""

import base64
import time

import cv2
import numpy as np
import pytest
from starlette.websockets import WebSocketDisconnect

from dancecoach import synthetic
from tests.conftest import MODEL, FakeExtractor, requires_model
from tests.integration.test_api_phase3c import _analyse, _h, _reg


def _lm(seq, i):
    return seq.landmarks[i].tolist()


def test_live_websocket_scoring(client_factory):
    c, _ = client_factory(lambda: FakeExtractor())
    ref = synthetic.routine_sequence("demo-arm-waves", duration_s=12.0)
    bent = synthetic.generate(lambda t: {**synthetic.ROUTINES["demo-arm-waves"]["motion"](t),
                                         "l_el": 100.0, "r_el": 100.0}, 4.0, 30.0)
    with c.websocket_connect("/api/v1/live?routine_id=1&difficulty=intermediate") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready" and ready["routine"]["id"] == 1
        assert ready["routine"]["ref_frames"] > 0 and "never saved" in ready["privacy"]
        scores = []
        for i in range(0, 60, 5):
            ws.send_json({"type": "landmarks", "landmarks": _lm(ref, i), "width": ref.width, "height": ref.height,
                          "t_ms": i * 1000 / 30})
            out = ws.receive_json()
            assert out["type"] == "score" and out["frame_idx"] == len(scores)
            assert 0 <= out["live_posture_score"] <= 100 and isinstance(out["cue"], str) and out["cue"]
            scores.append(out["live_posture_score"])
        assert min(scores) >= 99.0
        ws.send_json({"type": "landmarks", "landmarks": _lm(bent, 30), "width": 640, "height": 480, "t_ms": 1000})
        out = ws.receive_json()
        assert 0 <= out["live_posture_score"] < 90 and out["worst_joint"].endswith("elbow")
        assert out["error_deg"] > 10 and "elbow" in out["cue"].lower()
        ws.send_json({"type": "landmarks", "landmarks": [[0, 0]] * 5})
        assert ws.receive_json()["code"] == "VALIDATION_ERROR"          # bad frame: connection stays open
        ws.send_text("not json")
        assert ws.receive_json()["type"] == "error"
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"
        ws.send_json({"type": "reset"})
        assert ws.receive_json()["type"] == "reset_ok"
        ws.send_json({"type": "landmarks", "landmarks": _lm(ref, 0), "width": 640, "height": 480, "t_ms": 0})
        assert ws.receive_json()["frame_idx"] == 0


def test_live_websocket_rejects_bad_routine_and_auth(client_factory, tmp_path):
    c, _ = client_factory(lambda: FakeExtractor())
    with c.websocket_connect("/api/v1/live?routine_id=999") as ws:
        assert ws.receive_json()["code"] == "ROUTINE_NOT_FOUND"
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    with c.websocket_connect("/api/v1/live?routine_id=1&difficulty=expert") as ws:
        assert ws.receive_json()["code"] == "VALIDATION_ERROR"
    with c.websocket_connect("/api/v1/live?routine_id=1&token=garbage") as ws:
        assert ws.receive_json()["code"] == "UNAUTHENTICATED"
    c2, _ = client_factory(lambda: FakeExtractor(), auth_mode="on", data_dir=tmp_path / "d2")
    with c2.websocket_connect("/api/v1/live?routine_id=1") as ws:
        assert ws.receive_json()["code"] == "UNAUTHENTICATED"
    tok = _reg(c2).json()["access_token"]
    with c2.websocket_connect(f"/api/v1/live?routine_id=1&token={tok}") as ws:
        assert ws.receive_json()["type"] == "ready"


def test_live_websocket_jpeg_without_model_is_graceful(client_factory):
    c, _ = client_factory(lambda: FakeExtractor())
    ok, buf = cv2.imencode(".jpg", np.full((120, 160, 3), 128, np.uint8))
    with c.websocket_connect("/api/v1/live?routine_id=1") as ws:
        ws.receive_json()
        ws.send_json({"type": "frame", "image": "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()})
        assert ws.receive_json()["code"] == "LIVE_IMAGE_UNSUPPORTED"
        ws.send_json({"type": "frame", "image": "%%%notbase64"})
        assert ws.receive_json()["code"] == "VALIDATION_ERROR"


@requires_model
def test_live_websocket_jpeg_real_mediapipe_no_person(client_factory):
    from dancecoach.pose_extractor import PoseExtractor

    c, app = client_factory(lambda: PoseExtractor(MODEL))
    ok, buf = cv2.imencode(".jpg", np.full((240, 320, 3), 128, np.uint8))
    data_dir = app.state.ctx.settings.data_dir
    before = sorted(p for p in data_dir.rglob("*") if p.is_file())
    with c.websocket_connect("/api/v1/live?routine_id=1") as ws:
        ws.receive_json()
        ws.send_json({"type": "frame", "image": base64.b64encode(buf.tobytes()).decode(), "t_ms": 0})
        out = ws.receive_json()
        assert out["type"] == "score" and out["live_posture_score"] is None and out["person_detected"] is False
    assert sorted(p for p in data_dir.rglob("*") if p.is_file()) == before      # nothing written to disk


def test_badges_endpoint_and_mistakes_in_results(client_factory, clip_4s):
    c, _ = client_factory(lambda: FakeExtractor(), auth_mode="optional")
    tok = _reg(c).json()["access_token"]
    b0 = c.get("/api/v1/progress/badges", headers=_h(tok)).json()
    assert b0["earned_count"] == 0 and len(b0["locked"]) == 8
    with open(clip_4s, "rb") as f:
        r = c.post("/api/v1/analysis", data={"routine_id": "1", "consent_confirmed": "true", "difficulty": "pro"},
                   files={"video": ("v.mp4", f, "video/mp4")}, headers=_h(tok))
    sid = r.json()["session_id"]
    for _ in range(600):
        st = c.get(f"/api/v1/analysis/{sid}/status", headers=_h(tok)).json()
        if st["status"] in ("done", "failed"):
            break
        time.sleep(0.1)
    assert st["status"] == "done"
    res = c.get(f"/api/v1/analysis/{sid}/results", headers=_h(tok)).json()
    assert res["mistakes"]["version"] == "mk-1" and isinstance(res["mistakes"]["items"], list)
    assert isinstance(res["coaching"]["mistakes"], list)
    b = c.get("/api/v1/progress/badges", headers=_h(tok)).json()
    earned = {x["key"] for x in b["earned"]}
    assert {"first_step", "pro_challenger"} <= earned and "streak_7" not in earned
    assert b["earned_count"] + len(b["locked"]) == b["total"] == 8 and b["streaks"]["current_days"] == 1
    assert _analyse(c, clip_4s)    # a guest session must not leak into this user's badges
    assert c.get("/api/v1/progress/badges", headers=_h(tok)).json()["earned_count"] == b["earned_count"]
