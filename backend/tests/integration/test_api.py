"""IT-UPL-01..04, IT-JOB-01/02/04/05/06, IT-RES-01/02, IT-MED-01, IT-LIB-01, IT-HLTH-01, IT-META-01."""

from pathlib import Path

import pytest

from tests.conftest import MEDIA, FakeExtractor, requires_model, requires_real_clip, wait_done, write_clip

FORM = {"routine_id": "1", "consent_confirmed": "true"}


def _upload(c, path: Path, name: str | None = None, **form):
    data = {**FORM, **{k: str(v).lower() if isinstance(v, bool) else str(v) for k, v in form.items()}}
    with open(path, "rb") as f:
        return c.post("/api/v1/analysis", data=data, files={"video": (name or path.name, f, "video/mp4")})


def _tmp_empty(app) -> bool:
    return not any((app.state.ctx.storage.root / "tmp_uploads").iterdir())


def test_health_meta_routines(client_factory):
    c, _ = client_factory(lambda: FakeExtractor())
    assert c.get("/api/v1/health").json()["status"] == "ok"
    m = c.get("/api/v1/meta").json()
    assert m["auth_mode"] == "optional" and m["limits"]["min_duration_s"] == 3
    r = c.get("/api/v1/routines").json()
    assert r["total"] == 3 and {i["slug"] for i in r["items"]} >= {"demo-arm-waves"}
    assert c.get("/api/v1/routines/1").json()["ingest_status"] == "ready"
    assert c.get("/api/v1/routines/999").json()["error"]["code"] == "NOT_FOUND"


def test_upload_poll_done_and_video_deleted(client_factory, clip_4s):
    c, app = client_factory(lambda: FakeExtractor("demo-arm-waves", seconds=12.0))  # same length as the 12 s reference
    r = _upload(c, clip_4s, difficulty="beginner")
    assert r.status_code == 202, r.text
    sid = r.json()["session_id"]
    st = wait_done(c, sid)
    assert st["status"] == "done" and st["progress_pct"] == 100 and st["upload_deleted"] is True
    res = c.get(f"/api/v1/analysis/{sid}/results").json()
    assert res["scores"]["overall"]["score"] == pytest.approx(100.0, abs=0.01)  # fake returns the same routine
    assert [m["key"] for m in res["scores"]["metrics"]] == ["posture", "synchronization", "body_movement", "rhythm", "balance"]
    assert all(m["score"] is None or 0 <= m["score"] <= 100 for m in res["scores"]["metrics"])
    assert res["media"]["ghost_overlay"]["available"] and isinstance(res["timeline"], list)
    assert c.get(f"/api/v1/analysis/{sid}/media/ghost_overlay").status_code == 200
    assert c.get(f"/api/v1/sessions/{sid}/videos/ghost_overlay").status_code == 200
    assert c.get(f"/api/v1/analysis/{sid}/data").json()["fps"] == 15
    assert res["session"]["video_deleted_at"] is not None and len(res["joints"]) == 9
    assert _tmp_empty(app) and not list((app.state.ctx.storage.root / "retained").iterdir())
    v = c.get(f"/api/v1/analysis/{sid}/media/side_by_side", headers={"Range": "bytes=0-99"})
    assert v.status_code == 206 and len(v.content) == 100
    assert c.get(f"/api/v1/analysis/{sid}/media/original").json()["error"]["code"] == "MEDIA_DELETED"
    combo = c.get(f"/api/v1/sessions/{sid}").json()  # brief alias
    assert combo["status"] == "done" and combo["results"]["scores"]["overall"]["score"] is not None
    assert c.get(f"/api/v1/sessions/{sid}/videos/side_by_side").status_code == 200


def test_retain_video_opt_in(client_factory, clip_4s):
    c, app = client_factory(lambda: FakeExtractor())
    sid = _upload(c, clip_4s, retain_video=True).json()["session_id"]
    assert wait_done(c, sid)["status"] == "done"
    assert app.state.ctx.storage.find_retained(sid) is not None and _tmp_empty(app)
    assert c.get(f"/api/v1/analysis/{sid}/media/original").status_code == 200


def test_sync_upload_errors_leave_nothing(client_factory, tmp_path):
    c, app = client_factory(lambda: FakeExtractor(), max_upload_mb=1)
    txt = tmp_path / "x.mkv"
    txt.write_text("not video")
    e = _upload(c, txt).json()["error"]
    assert e["code"] == "UNSUPPORTED_FORMAT" and e["status"] == 415
    spoof = tmp_path / "spoof.mp4"
    spoof.write_bytes(b"MZ" + b"\x00" * 2000)
    assert _upload(c, spoof).json()["error"]["code"] == "UNSUPPORTED_FORMAT"
    short = write_clip(tmp_path / "short.mp4", 1)
    r = _upload(c, short)
    assert r.status_code == 422 and r.json()["error"]["code"] == "VIDEO_TOO_SHORT"
    big = tmp_path / "big.mp4"
    big.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * (1024 * 1024 + 10))
    r = _upload(c, big)
    assert r.status_code == 413 and r.json()["error"]["code"] == "FILE_TOO_LARGE"
    corrupt = tmp_path / "c.mp4"
    corrupt.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 1000)
    assert _upload(c, corrupt).json()["error"]["code"] == "VIDEO_UNREADABLE"
    assert _tmp_empty(app)


def test_consent_routine_and_validation_errors(client_factory, clip_4s):
    c, _ = client_factory(lambda: FakeExtractor())
    assert _upload(c, clip_4s, consent_confirmed=False).json()["error"]["code"] == "CONSENT_REQUIRED"
    assert _upload(c, clip_4s, routine_id=999).json()["error"]["code"] == "NOT_FOUND"
    assert _upload(c, clip_4s, difficulty="legend").json()["error"]["code"] == "VALIDATION_ERROR"


def test_too_many_active_jobs(client_factory, clip_4s):
    c, app = client_factory(lambda: FakeExtractor(), start_worker=False)
    assert _upload(c, clip_4s).status_code == 202
    r = _upload(c, clip_4s)
    assert r.status_code == 429 and r.headers["Retry-After"] and r.json()["error"]["code"] == "TOO_MANY_ACTIVE_JOBS"


def test_results_not_ready_and_unknown(client_factory, clip_4s):
    c, _ = client_factory(lambda: FakeExtractor(), start_worker=False)
    sid = _upload(c, clip_4s).json()["session_id"]
    r = c.get(f"/api/v1/analysis/{sid}/results")
    assert r.status_code == 409 and r.json()["error"]["code"] == "SESSION_NOT_READY"
    assert c.get("/api/v1/analysis/not-a-uuid/status").status_code == 404


def test_no_person_failure_deletes_upload(client_factory, clip_4s):
    c, app = client_factory(lambda: FakeExtractor(person=False))
    sid = _upload(c, clip_4s).json()["session_id"]
    st = wait_done(c, sid)
    assert st["status"] == "failed" and st["error"]["code"] == "NO_PERSON_DETECTED"
    assert st["upload_deleted"] and _tmp_empty(app)
    r = c.get(f"/api/v1/analysis/{sid}/results")
    assert r.json()["error"]["code"] == "SESSION_FAILED"


class Boom(FakeExtractor):
    def extract(self, path, progress=None):
        raise RuntimeError("injected")


def test_injected_exception_still_deletes_upload(client_factory, clip_4s):
    c, app = client_factory(lambda: Boom())
    sid = _upload(c, clip_4s).json()["session_id"]
    st = wait_done(c, sid)
    assert st["error"]["code"] == "PIPELINE_ERROR" and _tmp_empty(app)


def test_ready_reports_missing_model(client_factory, tmp_path):
    c, _ = client_factory(lambda: FakeExtractor(), models_dir=tmp_path / "empty")
    r = c.get("/api/v1/health/ready")
    assert r.status_code == 503 and r.json()["error"]["details"]["checks"]["pose_model_file"] == "missing"


@requires_model
def test_real_model_blank_video_no_person(client_factory, tmp_path):
    c, app = client_factory()  # real MediaPipe extractor
    sid = _upload(c, write_clip(tmp_path / "blank.mp4", 4)).json()["session_id"]
    st = wait_done(c, sid)
    assert st["error"]["code"] == "NO_PERSON_DETECTED" and _tmp_empty(app)


@requires_model
@requires_real_clip
def test_real_model_dark_video_low_light(client_factory):
    c, app = client_factory()
    sid = _upload(c, MEDIA / "real_8s_dark.mp4").json()["session_id"]
    st = wait_done(c, sid)
    # Decision table: either a LOW_LIGHT failure (dark + low detection) or done with a LOW_LIGHT warning.
    if st["status"] == "failed":
        assert st["error"]["code"] == "LOW_LIGHT"
    else:
        codes = [w["code"] for w in c.get(f"/api/v1/analysis/{sid}/results").json()["warnings"]]
        assert "LOW_LIGHT" in codes
    assert _tmp_empty(app)


@requires_model
@requires_real_clip
def test_real_model_full_run(client_factory):
    c, app = client_factory()
    sid = _upload(c, MEDIA / "real_8s.mp4").json()["session_id"]
    st = wait_done(c, sid)
    assert st["status"] == "done", st
    res = c.get(f"/api/v1/analysis/{sid}/results").json()
    assert 0 <= res["scores"]["overall"]["score"] <= 100 and _tmp_empty(app)
