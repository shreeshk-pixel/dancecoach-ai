"""IT for Phase 3C: auth (JWT + Argon2id), admin guard, routine upload/delete, progress, coaching, PDF, LLM fallback."""

import io
import json

import httpx
from pypdf import PdfReader

from tests.conftest import FakeExtractor, wait_done

ADMIN = {"demo_admin_email": "admin@example.com", "demo_admin_password": "admin-pass-123456"}


def _reg(c, email="asha@example.com", pw="correct-horse-battery", name="Asha"):
    return c.post("/api/v1/auth/register", json={"email": email, "password": pw, "display_name": name,
                                                 "timezone": "Asia/Kolkata"})


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


def _analyse(c, clip, headers=None, routine_id=1):
    with open(clip, "rb") as f:
        r = c.post("/api/v1/analysis", data={"routine_id": str(routine_id), "consent_confirmed": "true"},
                   files={"video": ("v.mp4", f, "video/mp4")}, headers=headers or {})
    assert r.status_code == 202, r.text
    sid = r.json()["session_id"]
    st = c.get(f"/api/v1/analysis/{sid}/status", headers=headers or {}).json()
    import time
    for _ in range(600):
        if st["status"] in ("done", "failed"):
            break
        time.sleep(0.1)
        st = c.get(f"/api/v1/analysis/{sid}/status", headers=headers or {}).json()
    assert st["status"] == "done", st
    return sid


def test_register_login_me_and_errors(client_factory):
    c, app = client_factory(lambda: FakeExtractor())
    r = _reg(c)
    assert r.status_code == 201 and r.json()["user"]["role"] == "learner" and r.json()["token_type"] == "bearer"
    from app.db.models import User

    with app.state.ctx.session_factory() as db:
        assert db.query(User).filter_by(email="asha@example.com").one().password_hash.startswith("$argon2id$")
    assert _reg(c).json()["error"]["code"] == "EMAIL_TAKEN"
    assert _reg(c, "b@example.com", pw="short").json()["error"]["code"] == "VALIDATION_ERROR"
    assert _reg(c, "not-an-email").status_code == 422
    tok = c.post("/api/v1/auth/login", json={"email": "ASHA@example.com", "password": "correct-horse-battery"}).json()["access_token"]  # noqa: E501
    me = c.get("/api/v1/auth/me", headers=_h(tok)).json()["user"]
    assert me["display_name"] == "Asha" and me["timezone"] == "Asia/Kolkata" and "password_hash" not in me
    bad = c.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "nope-nope-nope"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert c.get("/api/v1/auth/me").json()["error"]["code"] == "UNAUTHENTICATED"
    assert c.get("/api/v1/auth/me", headers=_h("garbage")).status_code == 401
    assert c.get("/api/v1/progress", headers=_h("garbage")).status_code == 401   # bad token never falls back to guest
    p = c.patch("/api/v1/auth/me", headers=_h(tok), json={"preferred_difficulty": "pro"}).json()["user"]
    assert p["preferred_difficulty"] == "pro"
    g = c.post("/api/v1/auth/guest").json()
    assert g["user"]["is_guest"] is True


def test_auth_mode_on_requires_token_and_optional_allows_guest(client_factory, clip_4s):
    c, _ = client_factory(lambda: FakeExtractor(), auth_mode="on")
    assert c.get("/api/v1/progress").json()["error"]["code"] == "UNAUTHENTICATED"
    assert c.get("/api/v1/routines").status_code == 200  # library is public
    tok = _reg(c).json()["access_token"]
    assert c.get("/api/v1/progress", headers=_h(tok)).status_code == 200


def test_admin_guard_upload_and_delete_routine(client_factory, clip_4s):
    c, app = client_factory(lambda: FakeExtractor("demo-step-touch", seconds=6.0), **ADMIN)
    form = {"title": "My Salsa Basic", "style": "Salsa", "difficulty": "beginner", "bpm": "100", "description": "Test"}

    def up(headers=None):
        with open(clip_4s, "rb") as f:
            return c.post("/api/v1/routines", data=form, files={"video": ("ref.mp4", f, "video/mp4")}, headers=headers or {})

    assert up().json()["error"]["code"] == "UNAUTHENTICATED"
    learner = _reg(c).json()["access_token"]
    assert up(_h(learner)).json()["error"]["code"] == "FORBIDDEN"
    assert c.delete("/api/v1/routines/1", headers=_h(learner)).status_code == 403
    admin = c.post("/api/v1/auth/login", json={"email": ADMIN["demo_admin_email"],
                                               "password": ADMIN["demo_admin_password"]}).json()
    assert admin["user"]["role"] == "admin"
    r = up(_h(admin["access_token"]))
    assert r.status_code == 201, r.text
    rt = r.json()
    assert rt["slug"] == "my-salsa-basic" and rt["style"] == "salsa" and rt["ingest_status"] == "ready" and rt["bpm"] == 100
    assert rt["description"] == "Test" and rt["has_video"] is False
    storage = app.state.ctx.storage
    assert storage.reference_pose(rt["id"]).exists()
    assert not any((storage.root / "tmp_uploads").iterdir())  # raw reference video deleted after extraction
    assert up(_h(admin["access_token"])).json()["slug"] == "my-salsa-basic-2"
    # unsupported file
    bad = c.post("/api/v1/routines", data=form, files={"video": ("x.txt", b"hello", "text/plain")}, headers=_h(admin["access_token"]))  # noqa: E501
    assert bad.json()["error"]["code"] == "UNSUPPORTED_FORMAT"
    # used routine -> deactivated; unused -> deleted with files
    _analyse(c, clip_4s, _h(learner), routine_id=rt["id"])
    d = c.delete(f"/api/v1/routines/{rt['id']}", headers=_h(admin["access_token"])).json()
    assert d["action"] == "deactivated" and c.get(f"/api/v1/routines/{rt['id']}").status_code == 404
    rid2 = rt["id"] + 1
    d2 = c.delete(f"/api/v1/routines/{rid2}", headers=_h(admin["access_token"])).json()
    assert d2["action"] == "deleted" and not storage.reference_pose(rid2).exists()
    assert c.delete("/api/v1/routines/9999", headers=_h(admin["access_token"])).status_code == 404


def test_progress_coaching_pdf_and_signed_media(client_factory, clip_4s):
    c, app = client_factory(lambda: FakeExtractor("demo-squat-reach", seconds=12.0))
    tok = _reg(c).json()["access_token"]
    s1 = _analyse(c, clip_4s, _h(tok))
    s2 = _analyse(c, clip_4s, _h(tok))
    res = c.get(f"/api/v1/analysis/{s2}/results", headers=_h(tok)).json()
    co = res["coaching"]
    assert co["text_source"] == "template" and res["session"]["llm_status"] == "disabled"
    assert co["summary"] and co["issues"] and co["drills"] and co["issues"][0]["rank"] == 1
    assert "° " in co["issues"][0]["text"] or " s " in co["issues"][0]["text"]
    # other users / the anonymous guest cannot see this session
    assert c.get(f"/api/v1/analysis/{s2}/results").status_code == 404
    # signed media + pdf URLs work without the header (for <video src> / downloads)
    url = res["media"]["ghost_overlay"]["url"]
    assert "?st=" in url and c.get(url).status_code == 200
    assert c.get(f"/api/v1/analysis/{s2}/media/ghost_overlay?st=bad").status_code == 401
    assert c.get(f"/api/v1/analysis/{s1}/media/ghost_overlay?" + url.split("?")[1]).status_code == 401  # bound to s2
    pdf = c.get(res["pdf_url"])
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"].startswith('attachment; filename="dancecoach-report-')
    assert "asha" not in pdf.headers["content-disposition"].lower()
    assert b"/Subtype /Image" not in pdf.content and len(PdfReader(io.BytesIO(pdf.content)).pages) >= 1
    assert c.get(f"/api/v1/sessions/{s2}/report.pdf", headers=_h(tok)).status_code == 200
    pr = c.get("/api/v1/progress", headers=_h(tok)).json()
    sm = pr["summary"]
    assert sm["total_sessions"] == 2 and sm["completed_sessions"] == 2
    assert sm["current_streak_days"] == 1 and sm["longest_streak_days"] == 1
    assert [h["session_id"] for h in pr["history"]][0] in (s1, s2) and len(pr["trend"]) == 2
    assert set(pr["trend"][0]) >= {"overall", "posture", "synchronization", "body_movement", "rhythm", "balance"}
    assert pr["per_routine"][0]["sessions"] == 2 and sm["best_score"] >= sm["average_score"]
    assert c.get("/api/v1/progress").json()["summary"]["total_sessions"] == 0   # guest sees only own history
    from app.db.models import Feedback

    with app.state.ctx.session_factory() as db:
        kinds = {f.kind for f in db.query(Feedback).filter_by(session_id=s2)}
    assert kinds >= {"summary", "issue"}


def test_pdf_not_ready_conflict(client_factory, clip_4s):
    c, app = client_factory(lambda: FakeExtractor(), start_worker=False)
    with open(clip_4s, "rb") as f:
        sid = c.post("/api/v1/analysis", data={"routine_id": "1", "consent_confirmed": "true"},
                     files={"video": ("v.mp4", f, "video/mp4")}).json()["session_id"]
    assert c.get(f"/api/v1/analysis/{sid}/report.pdf").json()["error"]["code"] == "SESSION_NOT_READY"


def test_llm_enabled_rewrite_and_fallback_in_worker(client_factory, clip_4s):
    sent = []

    def handler(req):
        sent.append(json.loads(req.content))
        return httpx.Response(503, json={"error": "overloaded"})

    c, app = client_factory(lambda: FakeExtractor("demo-squat-reach", seconds=12.0), enable_llm_feedback=True,
                            anthropic_api_key="test-key")
    app.state.ctx.llm_transport = httpx.MockTransport(handler)
    assert c.get("/api/v1/meta").json()["llm_enabled"] is True
    sid = wait_done(c, _analyse(c, clip_4s))["session_id"]
    res = c.get(f"/api/v1/analysis/{sid}/results").json()
    assert sent and res["session"]["llm_status"] == "failed" and res["coaching"]["text_source"] == "template"
    assert any(w["code"] == "LLM_FALLBACK_USED" for w in res["warnings"])
    blob = json.dumps(sent[0])
    assert sid not in blob and "v.mp4" not in blob and "tmp_uploads" not in blob
