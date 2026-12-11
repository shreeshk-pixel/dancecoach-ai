"""UT-FB-01..05: rule-based feedback engine and the numbers-only LLM rewrite (mocked transport, no network)."""

import json
import re

import httpx
import pytest

from dancecoach import synthetic
from dancecoach.config import DIFFICULTY_BANDS, Difficulty
from dancecoach.feedback import (LlmConfig, build_llm_payload, generate_feedback, joint_cue, llm_status_for,
                                 merge_windows, rewrite_with_llm)
from dancecoach.pipeline import analyse_poses

BAND = DIFFICULTY_BANDS[Difficulty.INTERMEDIATE]
METRICS = [{"key": "posture", "score": 62.0, "available": True}, {"key": "synchronization", "score": 88.0, "available": True},
           {"key": "body_movement", "score": 71.0, "available": True}, {"key": "rhythm", "score": None, "available": False},
           {"key": "balance", "score": 93.0, "available": True}]
JS = {"left_elbow": {"mean_dev": 18.0, "max_dev": 31.0, "pct_yellow": 0.3, "pct_red": 0.2},
      "right_knee": {"mean_dev": 2.5, "max_dev": 6.0, "pct_yellow": 0.0, "pct_red": 0.0}}


def _cand(joint, s, e, peak, dev, imp, sev="major", metric="posture", lag=None):
    return {"metric": metric, "joint": joint, "start": s, "end": e, "peak": peak, "importance": imp,
            "error_deg": dev, "lag_ms": lag, "severity": sev}


def test_cue_exact_style():
    assert joint_cue("left_shoulder", -25.0, 12.3, 11.0, 13.4) == (
        "Left arm was 25° lower than the reference at 0:12 — lift it slightly higher from the shoulder through 0:11–0:13.")
    assert joint_cue("left_elbow", -25.0, 12.0, 12.0, 12.4).startswith("Left elbow was 25° more bent than the reference at 0:12 — ")  # noqa: E501
    assert "straighter" in joint_cue("right_knee", 14, 3, 2, 4) and "image-right" in joint_cue("spine", 9, 1, 0, 2)


def test_merge_overlapping_and_nearby_windows():
    c = [_cand("left_elbow", 10, 30, 20, -25, 100), _cand("left_shoulder", 25, 40, 30, -12, 40, "minor"),
         _cand("right_knee", 44, 50, 46, 15, 10, "minor"),   # gap 4 frames <= 0.5 s at 15 fps -> merged
         _cand("spine", 100, 110, 105, 8, 20, "minor")]
    m = merge_windows(c, fps=15)
    assert len(m) == 2
    assert m[0]["joint"] == "left_elbow" and m[0]["joints"] == ["left_elbow", "left_shoulder", "right_knee"]
    assert (m[0]["start"], m[0]["end"], m[0]["importance"], m[0]["severity"]) == (10, 50, 150, "major")


def test_generate_feedback_ranks_strengths_summary_drills():
    c = [_cand("spine", 100, 110, 105, 8, 20, "minor"), _cand("left_elbow", 10, 30, 20, -25, 100),
         _cand(None, 200, 240, 220, None, 300, metric="synchronization", lag=600)]
    fb = generate_feedback(METRICS, 75.4, JS, c, 15.0, BAND, "intermediate")
    assert [i["rank"] for i in fb["issues"]] == [1, 2, 3]
    assert fb["issues"][0]["metric"] == "synchronization" and "0.6 s behind" in fb["issues"][0]["text"]
    assert fb["issues"][1]["text"].startswith("Left elbow was 25° more bent than the reference at 0:01")
    assert any(s["joint"] == "right_knee" for s in fb["strengths"]) and any(s["metric"] == "balance" for s in fb["strengths"])
    assert "Overall 75/100" in fb["summary"] and "Balance (93)" in fb["summary"] and "Posture (62)" in fb["summary"]
    assert {d["key"] for d in fb["drills"]} >= {"timing", "arms"} and len(fb["drills"]) <= 3
    assert fb["text_source"] == "template" and json.dumps(fb)


def test_pipeline_feedback_offline_for_injected_error(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    ref = synthetic.routine_sequence("demo-step-touch", duration_s=10)
    base = synthetic.ROUTINES["demo-step-touch"]["motion"]
    bad = synthetic.generate(lambda t: {**base(t), "l_el": 150.0} if 4.0 <= t <= 6.0 else base(t), 10)
    c = analyse_poses(bad, ref, ref_bpm=110, full=True)
    top = c.coaching["issues"][0]
    assert "elbow" in top["joint"] and re.match(r"^(Left|Right) elbow was \d+° (more bent|straighter) than the reference at 0:0\d — ", top["text"])  # noqa: E501
    assert c.coaching["summary"] and c.coaching["drills"]


# ---------------- LLM (optional, numbers only) ----------------
FORBIDDEN_KEY_PARTS = ("video", "frame", "image", "path", "file", "email", "user", "name", "session", "landmark", "pixel",
                       "base64", "url", "title", "id")


def _coaching():
    c = [_cand("left_elbow", 10, 30, 20, -25, 100), _cand("spine", 100, 110, 105, 8, 20, "minor")]
    return generate_feedback(METRICS, 75.4, JS, c, 15.0, BAND, "intermediate")


def _walk(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from _walk(v, f"{path}.{k}" if path else k)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v, path + "[]")
    else:
        yield path, o


def test_llm_payload_contains_only_numeric_metric_fields():
    """Privacy proof: capture the real outbound request (MockTransport) and inspect every field."""
    captured = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured["url"], captured["headers"], captured["body"] = str(req.url), req.headers, json.loads(req.content)
        return httpx.Response(200, json={"content": [{"type": "tool_use", "name": "submit_coaching", "input": {
            "summary": "Nice work!", "strengths": [], "issues": [], "drills": []}}]})

    coaching = _coaching()
    payload = build_llm_payload(coaching, METRICS, 75.4, JS, "intermediate", "hip-hop", 96.0)
    cfg = LlmConfig(enabled=True, api_key="test-key", base_url="https://api.anthropic.test")
    _, status, _ = rewrite_with_llm(coaching, payload, cfg, httpx.MockTransport(handler))
    assert status == "ok" and captured["url"] == "https://api.anthropic.test/v1/messages"
    body = captured["body"]
    assert set(body) == {"model", "max_tokens", "system", "messages", "tools", "tool_choice"}
    blocks = [b for m in body["messages"] for b in m["content"]]
    assert all(b["type"] == "text" for b in blocks) and len(blocks) == 1      # no image / document blocks
    sent = json.loads(blocks[0]["text"])
    allowed_top = {"schema_version", "difficulty", "routine_style", "routine_bpm", "scores", "joint_errors", "issues",
                   "strengths", "drills", "style_instructions"}
    assert set(sent) == allowed_top
    leaves = list(_walk(sent))
    for key, val in leaves:
        last = key.split(".")[-1].replace("[]", "")
        if key != "drills[].title":  # fixed drill-library title, not user / routine data
            assert not any(p in last.lower() for p in FORBIDDEN_KEY_PARTS), key
        assert val is None or isinstance(val, (int, float, str)), key
        if isinstance(val, str):
            assert len(val) <= 600
            assert not re.search(r"[A-Za-z]:\\|/home/|/tmp/|\.mp4|\.webm|\.mov|\.avi|@|data:|base64", val), (key, val)
            assert not re.fullmatch(r"[A-Za-z0-9+/=]{80,}", val), key  # no blobs
    numeric = [v for k, v in leaves if isinstance(v, (int, float))]
    assert numeric and all(isinstance(v, (int, float)) for v in numeric)
    assert sent["scores"]["overall"] == 75.4 and sent["scores"]["rhythm"] is None


def test_llm_payload_model_forbids_extra_fields():
    from pydantic import ValidationError

    from dancecoach.feedback import LlmPayload

    p = build_llm_payload(_coaching(), METRICS, 75.4, JS, "intermediate", "hip-hop", 96.0).model_dump()
    with pytest.raises(ValidationError):
        LlmPayload(**{**p, "video_path": "/tmp/x.mp4"})


def test_llm_rewrite_applied_with_number_check():
    coaching = _coaching()
    t1 = coaching["issues"][0]["text_template"]

    def handler(req):
        return httpx.Response(200, json={"content": [{"type": "tool_use", "name": "submit_coaching", "input": {
            "summary": "Great energy at 75/100! Let's polish those arms.",
            "strengths": [{"index": 0, "text": "Lovely steady right knee, within 2.5 degrees? no: 99"}],
            "issues": [{"rank": 1, "text": "At 0:01 your left elbow bent 25° more than the reference (0:00–0:02) — reach out longer!"},  # noqa: E501
                       {"rank": 2, "text": "Torso leaned 77° — invented number"}],
            "drills": [{"key": "arms", "how": "Freeze each arm shape and copy it slowly."}]}}]})

    out, status, _ = rewrite_with_llm(coaching, build_llm_payload(coaching, METRICS, 75.4, JS, "intermediate", "pop", None),
                                      LlmConfig(enabled=True, api_key="k"), httpx.MockTransport(handler))
    assert status == "ok" and out["text_source"] == "llm"
    assert out["issues"][0]["text"].startswith("At 0:01") and out["issues"][0]["text_template"] == t1
    assert out["issues"][1]["text"] == out["issues"][1]["text_template"]   # invented number -> template kept
    assert out["summary"].startswith("Great energy")


@pytest.mark.parametrize("resp", [httpx.Response(500, json={}), httpx.Response(200, content=b"not json"),
                                  httpx.Response(200, json={"content": [{"type": "text", "text": "sorry"}]}),
                                  httpx.Response(200, json={"content": [{"type": "tool_use", "name": "submit_coaching",
                                                                         "input": {"summary": ""}}]})])
def test_llm_failures_fall_back_to_rule_based(resp):
    coaching = _coaching()
    out, status, err = rewrite_with_llm(coaching, build_llm_payload(coaching, METRICS, 75.4, JS, "pro", "pop", None),
                                        LlmConfig(enabled=True, api_key="k", retries=0), httpx.MockTransport(lambda r: resp))
    assert status == "failed" and err and out == coaching


def test_llm_network_error_and_disabled_states():
    coaching = _coaching()
    p = build_llm_payload(coaching, METRICS, 75.4, JS, "pro", "pop", None)

    def boom(req):
        raise httpx.ConnectError("offline")

    out, status, _ = rewrite_with_llm(coaching, p, LlmConfig(enabled=True, api_key="k"), httpx.MockTransport(boom))
    assert status == "failed" and out is coaching
    assert llm_status_for(LlmConfig()) == "disabled" and llm_status_for(LlmConfig(enabled=True)) == "not_configured"
    called = []
    out, status, _ = rewrite_with_llm(coaching, p, LlmConfig(enabled=False, api_key="k"),
                                      httpx.MockTransport(lambda r: called.append(1)))
    assert status == "disabled" and not called
