"""Feedback engine: ranked coaching cues, strengths, summary and drills (offline), plus an optional
numbers-only LLM rewrite through the Anthropic Messages API.

Offline engine (always runs, no network, no API key):
  1. Candidates come from :func:`dancecoach.timeline.problem_moments` (per-joint posture runs and
     timing-lag runs, already on the learner time base after DTW).
  2. Overlapping / nearby windows (gap <= ``merge_gap_s``) are merged into one issue; the joint with
     the largest importance (sum of degrees over the run) becomes the primary joint.
  3. Issues are ranked by importance and the top ``max_issues`` are kept.
  4. Each issue gets a cue in the form
     "Left elbow was 25° more bent than the reference at 0:12 — extend the arm a little more through 0:11–0:13."
  5. Strengths = best joints (low mean deviation, almost no red frames) and best metrics.
  6. Summary = overall band + strongest / weakest metric + first focus; drills are picked from a fixed
     library keyed by the joints / metrics that need work.

Optional LLM rewrite (``ENABLE_LLM_FEEDBACK=true`` and ``ANTHROPIC_API_KEY`` set):
  * The outbound payload is built ONLY from an allow-listed Pydantic model (``extra="forbid"``):
    difficulty, routine style/BPM, metric scores, per-joint error numbers and the template texts.
    There is no field for video, frames, images, file paths, user ids, names, emails or session ids.
  * The reply is requested as forced tool use (structured JSON), validated with Pydantic, and every
    number in a rewritten text must already exist in the text it replaces; otherwise that item keeps
    its template. Any network / API / parse error returns the rule-based output unchanged.
"""

from __future__ import annotations

import copy
import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import Band

log = logging.getLogger(__name__)

METRIC_LABELS = {"posture": "Posture", "synchronization": "Synchronization", "body_movement": "Body movement",
                 "rhythm": "Rhythm", "balance": "Balance"}
JOINT_LABELS = {
    "spine": "Torso", "left_shoulder": "Left arm", "right_shoulder": "Right arm",
    "left_elbow": "Left elbow", "right_elbow": "Right elbow", "left_hip": "Left hip", "right_hip": "Right hip",
    "left_knee": "Left knee", "right_knee": "Right knee", "left_ankle": "Left ankle", "right_ankle": "Right ankle",
}

DRILLS: dict[str, dict[str, str]] = {
    "arms": {"title": "Arm-line mirror drill",
             "how": "Play the reference at 0.5x and freeze on each arm position; copy it in front of a mirror and "
                    "hold for 2 counts before moving on.", "reps": "3 x 8 counts"},
    "legs": {"title": "Level-change pliés",
             "how": "Slow pliés and rises matching the reference knee depth; keep knees tracking over toes and "
                    "count 4 down, 4 up.", "reps": "2 sets of 8"},
    "torso": {"title": "Wall posture check",
              "how": "Stand with your back to a wall, stack ribs over hips, then step away and repeat the "
                     "section keeping that upright line.", "reps": "5 x 30 s"},
    "timing": {"title": "Count-along at half speed",
               "how": "Play the reference at 0.5x and count 1-8 aloud, starting each move exactly on the count; "
                      "then try 0.75x and 1x.", "reps": "3 run-throughs per speed"},
    "rhythm": {"title": "Clap-step on the beat",
               "how": "Clap on every beat for one phrase, then step on every beat, then add the arms; land each "
                      "accent on the beat, not after it.", "reps": "4 phrases"},
    "balance": {"title": "Single-leg holds",
                "how": "Balance on one leg with a soft knee and level hips, eyes on a fixed point; progress to "
                       "small arm movements.", "reps": "3 x 20 s each side"},
    "flow": {"title": "Shadow the reference",
             "how": "Dance along with the ghost overlay at 0.75x, focusing on matching the size and path of each "
                    "movement rather than individual poses.", "reps": "3 run-throughs"},
}
JOINT_DRILL = {"spine": "torso", "left_shoulder": "arms", "right_shoulder": "arms", "left_elbow": "arms",
               "right_elbow": "arms", "left_hip": "legs", "right_hip": "legs", "left_knee": "legs",
               "right_knee": "legs", "left_ankle": "balance", "right_ankle": "balance"}
METRIC_DRILL = {"posture": None, "synchronization": "timing", "body_movement": "flow", "rhythm": "rhythm",
                "balance": "balance"}


def fmt_time(t: float) -> str:
    """Seconds -> m:ss (e.g. 12.4 -> '0:12')."""
    t = max(0.0, float(t))
    return f"{int(t // 60)}:{int(t % 60):02d}"


def _window(start_s: float, end_s: float) -> str:
    a, b = fmt_time(start_s), fmt_time(end_s)
    return a if a == b else f"{a}–{b}"


def joint_cue(joint: str, signed_deg: float, peak_s: float, start_s: float, end_s: float) -> str:
    """Specific, actionable cue for one joint deviation (signed = learner angle - reference angle)."""
    a = abs(float(signed_deg))
    label = JOINT_LABELS.get(joint, joint.replace("_", " ").capitalize())
    at, through = fmt_time(peak_s), _window(start_s, end_s)
    if joint == "spine":
        side = "right" if signed_deg > 0 else "left"
        return (f"Torso leaned {a:.0f}° more to the image-{side} than the reference at {at} — "
                f"keep your chest stacked over your hips through {through}.")
    if joint.endswith("shoulder"):
        if signed_deg < 0:
            return (f"{label} was {a:.0f}° lower than the reference at {at} — "
                    f"lift it slightly higher from the shoulder through {through}.")
        return (f"{label} was {a:.0f}° higher than the reference at {at} — "
                f"lower it a little and keep the shoulder relaxed through {through}.")
    if joint.endswith("elbow"):
        if signed_deg < 0:
            return (f"{label} was {a:.0f}° more bent than the reference at {at} — "
                    f"extend the arm a little more through {through}.")
        return (f"{label} was {a:.0f}° straighter than the reference at {at} — "
                f"keep a softer bend in the elbow through {through}.")
    if joint.endswith("knee"):
        if signed_deg < 0:
            return (f"{label} was {a:.0f}° more bent than the reference at {at} — "
                    f"rise up slightly and don't sink as deep through {through}.")
        return (f"{label} was {a:.0f}° straighter than the reference at {at} — "
                f"bend the knee more and get lower into the move through {through}.")
    if joint.endswith("hip"):
        if signed_deg < 0:
            return (f"{label} was {a:.0f}° more folded than the reference at {at} — "
                    f"open up through the hip and stand taller through {through}.")
        return (f"{label} was {a:.0f}° more open than the reference at {at} — "
                f"fold a little more at the hip (lift the knee or hinge forward) through {through}.")
    return f"{label} differed by {a:.0f}° from the reference at {at} — match the reference shape through {through}."


def timing_cue(lag_ms: float, peak_s: float, start_s: float, end_s: float) -> str:
    """Cue for a timing (DTW lag) window. Positive lag = learner behind the reference."""
    s = abs(lag_ms) / 1000.0
    at, through = fmt_time(peak_s), _window(start_s, end_s)
    if lag_ms > 0:
        return (f"You were {s:.1f} s behind the reference at {at} — "
                f"anticipate the next move and start it on the count through {through}.")
    return (f"You were {s:.1f} s ahead of the reference at {at} — "
            f"wait for the count instead of rushing through {through}.")


def merge_windows(cands: list[dict], fps: float, merge_gap_s: float = 0.5) -> list[dict]:
    """Merge overlapping or nearby candidate windows (frame indices ``start``/``end``/``peak``).

    The member with the highest importance is the primary; importances are summed.
    """
    gap = int(round(merge_gap_s * fps))
    groups: list[list[dict]] = []
    for c in sorted(cands, key=lambda c: c["start"]):
        if groups and c["start"] - max(m["end"] for m in groups[-1]) <= gap:
            groups[-1].append(c)
        else:
            groups.append([c])
    out = []
    for g in groups:
        g = sorted(g, key=lambda c: -c["importance"])
        p = g[0]
        joints = []
        for m in g:
            if m.get("joint") and m["joint"] not in joints:
                joints.append(m["joint"])
        out.append({**p, "start": min(m["start"] for m in g), "end": max(m["end"] for m in g),
                    "importance": float(sum(m["importance"] for m in g)), "joints": joints,
                    "severity": "major" if any(m["severity"] == "major" for m in g) else "minor",
                    "members": len(g),
                    "timing_lag_ms": next((m.get("lag_ms") for m in g if m["metric"] == "synchronization"), None)})
    return out


def rank_issues(cands: list[dict], fps: float, ref_index, max_issues: int = 6, merge_gap_s: float = 0.5) -> list[dict]:
    """Merge, rank by importance and turn candidates into timeline/issue dicts with coaching cues."""
    merged = sorted(merge_windows(cands, fps, merge_gap_s), key=lambda c: -c["importance"])[:max_issues]
    issues = []
    for rank, c in enumerate(merged, start=1):
        start_s, end_s, peak_s = c["start"] / fps, c["end"] / fps, c["peak"] / fps
        if c["metric"] == "synchronization":
            text = timing_cue(c["lag_ms"], peak_s, start_s, end_s)
            deviation, unit = float(c["lag_ms"]), "ms"
        else:
            text = joint_cue(c["joint"], c["error_deg"], peak_s, start_s, end_s)
            deviation, unit = float(c["error_deg"]), "deg"
            others = [JOINT_LABELS.get(j, j).lower() for j in c["joints"][1:3]]
            if others:
                text += f" Also check your {' and '.join(others)} here."
            if c.get("timing_lag_ms") is not None and abs(c["timing_lag_ms"]) >= 100:
                word = "late" if c["timing_lag_ms"] > 0 else "early"
                text += f" Timing was also {abs(c['timing_lag_ms']) / 1000:.1f} s {word}."
        ref_peak = float(ref_index[c["peak"]]) / fps if ref_index is not None and len(ref_index) > c["peak"] else peak_s
        issues.append({"id": rank, "rank": rank, "kind": "issue", "metric": c["metric"], "joint": c.get("joint"),
                       "worst_joint": c.get("joint"), "joints": c.get("joints", []), "severity": c["severity"],
                       "start_s": round(start_s, 3), "end_s": round(end_s, 3), "peak_s": round(peak_s, 3),
                       "ref_peak_s": round(ref_peak, 3), "error_deg": c.get("error_deg"), "lag_ms": c.get("lag_ms"),
                       "deviation": round(deviation, 1), "unit": unit, "importance": round(c["importance"], 2),
                       "text": text[:600], "text_template": text[:600]})
    return issues


def _band_word(score: float) -> str:
    if score >= 85:
        return "excellent match"
    if score >= 70:
        return "good match"
    if score >= 50:
        return "developing"
    return "early stage"


def find_strengths(metrics: list[dict], joint_stats: dict[str, dict], band: Band, max_items: int = 4) -> list[dict]:
    """Best joints (mean deviation well inside the green band, <= 5% red frames) and best metrics."""
    out: list[dict] = []
    good_joints = sorted(((j, s) for j, s in joint_stats.items()
                          if s["mean_dev"] <= 0.6 * band.yellow and s["pct_red"] <= 0.05), key=lambda x: x[1]["mean_dev"])
    for j, s in good_joints[:2]:
        label = JOINT_LABELS.get(j, j)
        out.append({"kind": "strength", "metric": "posture", "joint": j, "deviation": round(s["mean_dev"], 1),
                    "unit": "deg", "severity": "good",
                    "text": f"{label} stayed within {max(1, round(s['mean_dev'])):.0f}° of the reference on average — "
                            f"solid, controlled line."})
    avail = sorted((m for m in metrics if m.get("available") and m.get("score") is not None), key=lambda m: -m["score"])
    phr = {"posture": "your joint angles closely follow the reference shapes",
           "synchronization": "your timing tracks the reference closely",
           "body_movement": "your movement paths and limb directions match well",
           "rhythm": "your accents land on the beat",
           "balance": "your hips and standing foot stay steady"}
    strong = [m for m in avail if m["score"] >= 80][:2] or avail[:1]
    for m in strong:
        rel = "" if m["score"] >= 80 else " (your relative strength)"
        out.append({"kind": "strength", "metric": m["key"], "joint": None, "deviation": round(m["score"], 1),
                    "unit": "score", "severity": "good",
                    "text": f"{METRIC_LABELS[m['key']]} scored {m['score']:.0f}/100{rel} — {phr[m['key']]}."})
    return out[:max_items]


def pick_drills(issues: list[dict], metrics: list[dict], max_items: int = 3) -> list[dict]:
    """Choose up to ``max_items`` drills for the top issues and the weakest metrics (< 70)."""
    keys: list[str] = []
    for it in issues:
        k = METRIC_DRILL.get(it["metric"]) if it["metric"] != "posture" else JOINT_DRILL.get(it.get("joint") or "")
        if k and k not in keys:
            keys.append(k)
    for m in sorted((m for m in metrics if m.get("available") and m.get("score") is not None), key=lambda m: m["score"]):
        k = METRIC_DRILL.get(m["key"])
        if m["score"] < 70 and k and k not in keys:
            keys.append(k)
    targets = {"arms": "shoulders and elbows", "legs": "hips and knees", "torso": "spine / posture",
               "timing": "synchronization", "rhythm": "rhythm", "balance": "balance", "flow": "body movement"}
    return [{"key": k, **DRILLS[k], "targets": targets[k]} for k in keys[:max_items]]


def build_summary(overall: float, metrics: list[dict], issues: list[dict], difficulty: str) -> str:
    """One or two sentence overall coaching summary (template)."""
    avail = [m for m in metrics if m.get("available") and m.get("score") is not None]
    s = f"Overall {overall:.0f}/100 on {difficulty} ({_band_word(overall)})."
    if avail:
        best = max(avail, key=lambda m: m["score"])
        worst = min(avail, key=lambda m: m["score"])
        s += f" Strongest area: {METRIC_LABELS[best['key']]} ({best['score']:.0f})."
        if worst["key"] != best["key"]:
            s += f" Biggest opportunity: {METRIC_LABELS[worst['key']]} ({worst['score']:.0f})."
    if issues:
        top = issues[0]
        where = JOINT_LABELS.get(top["joint"], "timing").lower() if top.get("joint") else "timing"
        s += f" Focus first on your {where} around {fmt_time(top['peak_s'])}."
    else:
        s += " No sustained problem moments were found — keep refining the details."
    return s[:600]


def generate_feedback(metrics: list[dict], overall: float, joint_stats: dict[str, dict], candidates: list[dict],
                      fps: float, band: Band, difficulty: str, ref_index=None, max_issues: int = 6,
                      merge_gap_s: float = 0.5) -> dict:
    """Rule-based coaching (100% offline). Returns a JSON-serialisable dict.

    Args:
        metrics: dicts with ``key``, ``score``, ``available``.
        overall: overall score 0-100.
        joint_stats: joint -> {mean_dev, max_dev, pct_yellow, pct_red}.
        candidates: raw candidates (frame-index windows) from ``timeline.problem_candidates``.
        fps: frame rate of the learner time base.
        band: difficulty band (degrees).
    """
    issues = rank_issues(candidates, fps, ref_index, max_issues, merge_gap_s)
    strengths = find_strengths(metrics, joint_stats, band)
    summary = build_summary(overall, metrics, issues, difficulty)
    return {"version": "fb-1", "text_source": "template", "summary": summary, "summary_template": summary,
            "issues": issues, "strengths": [{**s, "text_template": s["text"]} for s in strengths],
            "drills": pick_drills(issues, metrics), "overall_band": _band_word(overall)}


# ===================================================================================================
# Optional LLM rewrite (numbers only)
# ===================================================================================================
SCHEMA_VERSION = "dancecoach.feedback.v1"
METRIC_KEYS = ("posture", "synchronization", "body_movement", "rhythm", "balance")
JointName = Literal["spine", "left_shoulder", "right_shoulder", "left_elbow", "right_elbow", "left_hip", "right_hip",
                    "left_knee", "right_knee", "left_ankle", "right_ankle"]
MetricName = Literal["posture", "synchronization", "body_movement", "rhythm", "balance"]
STYLE_INSTRUCTIONS = ("Rewrite the summary, each issue and each strength in a friendly, encouraging dance-coach tone. "
                      "Keep every number, time and joint name exactly as given. Do not add new facts or numbers. "
                      "You may make each drill's 'how' clearer. Reply only by calling submit_coaching.")
SYSTEM_PROMPT = ("You are a supportive dance coach. You receive only numeric similarity metrics between a learner and "
                 "a reference routine, plus template coaching sentences. Rewrite them; never invent measurements.")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PayloadScores(_Strict):
    overall: float = Field(ge=0, le=100)
    posture: float | None = Field(None, ge=0, le=100)
    synchronization: float | None = Field(None, ge=0, le=100)
    body_movement: float | None = Field(None, ge=0, le=100)
    rhythm: float | None = Field(None, ge=0, le=100)
    balance: float | None = Field(None, ge=0, le=100)


class PayloadJointError(_Strict):
    joint: JointName
    mean_dev_deg: float
    max_dev_deg: float
    pct_red: float = Field(ge=0, le=1)


class PayloadIssue(_Strict):
    rank: int = Field(ge=1, le=50)
    metric: MetricName
    joint: JointName | None
    start_s: float = Field(ge=0)
    end_s: float = Field(ge=0)
    deviation: float
    unit: Literal["deg", "ms"]
    severity: Literal["minor", "major"]
    template_text: str = Field(max_length=600)


class PayloadStrength(_Strict):
    index: int = Field(ge=0, le=20)
    metric: MetricName
    joint: JointName | None
    value: float
    unit: Literal["deg", "score"]
    template_text: str = Field(max_length=300)


class PayloadDrill(_Strict):
    key: Literal["arms", "legs", "torso", "timing", "rhythm", "balance", "flow"]
    title: str = Field(max_length=80)
    how: str = Field(max_length=400)


class LlmPayload(_Strict):
    """The ONLY structure that may leave the machine. No media, paths, ids or personal data fields exist."""

    schema_version: Literal["dancecoach.feedback.v1"] = SCHEMA_VERSION
    difficulty: Literal["beginner", "intermediate", "pro"]
    routine_style: str = Field(max_length=40)
    routine_bpm: float | None = None
    scores: PayloadScores
    joint_errors: list[PayloadJointError]
    issues: list[PayloadIssue]
    strengths: list[PayloadStrength]
    drills: list[PayloadDrill]
    style_instructions: str = STYLE_INSTRUCTIONS


class ReplyIssue(BaseModel):
    rank: int
    text: str = Field(min_length=1, max_length=600)


class ReplyStrength(BaseModel):
    index: int
    text: str = Field(min_length=1, max_length=300)


class ReplyDrill(BaseModel):
    key: str
    how: str = Field(min_length=1, max_length=400)


class LlmReply(BaseModel):
    summary: str = Field(min_length=1, max_length=600)
    strengths: list[ReplyStrength] = Field(default_factory=list, max_length=10)
    issues: list[ReplyIssue] = Field(default_factory=list, max_length=50)
    drills: list[ReplyDrill] = Field(default_factory=list, max_length=10)


TOOL = {
    "name": "submit_coaching",
    "description": "Return the rewritten coaching feedback as structured JSON.",
    "input_schema": {
        "type": "object",
        "properties": {
            "summary": {"type": "string", "description": "Overall coaching summary, max 600 characters."},
            "strengths": {"type": "array", "items": {"type": "object", "properties": {
                "index": {"type": "integer"}, "text": {"type": "string"}}, "required": ["index", "text"]}},
            "issues": {"type": "array", "items": {"type": "object", "properties": {
                "rank": {"type": "integer"}, "text": {"type": "string"}}, "required": ["rank", "text"]}},
            "drills": {"type": "array", "items": {"type": "object", "properties": {
                "key": {"type": "string"}, "how": {"type": "string"}}, "required": ["key", "how"]}},
        },
        "required": ["summary", "strengths", "issues", "drills"],
    },
}


@dataclass(frozen=True)
class LlmConfig:
    """Runtime LLM settings (from the app's .env)."""

    enabled: bool = False
    api_key: str | None = None
    model: str = "claude-haiku-5-5"
    base_url: str = "https://api.anthropic.com"
    timeout_s: float = 20.0
    max_tokens: int = 1500
    retries: int = 1


def llm_status_for(cfg: LlmConfig) -> str:
    """'disabled' | 'not_configured' | 'pending' (call allowed)."""
    if not cfg.enabled:
        return "disabled"
    if not cfg.api_key:
        return "not_configured"
    return "pending"


def build_llm_payload(coaching: dict, metrics: list[dict], overall: float, joint_stats: dict[str, dict],
                      difficulty: str, routine_style: str, routine_bpm: float | None) -> LlmPayload:
    """Build the allow-listed, numbers-and-template-text-only payload (validated, extra keys forbidden)."""
    scores = {"overall": round(float(overall), 1)}
    for m in metrics:
        if m["key"] in METRIC_KEYS:
            scores[m["key"]] = round(float(m["score"]), 1) if m.get("available") and m.get("score") is not None else None
    return LlmPayload(
        difficulty=difficulty, routine_style=re.sub(r"[^A-Za-z0-9 \-]", "", str(routine_style))[:40],
        routine_bpm=round(float(routine_bpm), 1) if routine_bpm else None,
        scores=PayloadScores(**scores),
        joint_errors=[PayloadJointError(joint=j, mean_dev_deg=round(s["mean_dev"], 1), max_dev_deg=round(s["max_dev"], 1),
                                        pct_red=round(s["pct_red"], 3)) for j, s in joint_stats.items()],
        issues=[PayloadIssue(rank=i["rank"], metric=i["metric"], joint=i.get("joint"), start_s=round(i["start_s"], 1),
                             end_s=round(i["end_s"], 1), deviation=i["deviation"], unit=i["unit"],
                             severity=i["severity"], template_text=i["text_template"]) for i in coaching["issues"]],
        strengths=[PayloadStrength(index=k, metric=s["metric"], joint=s.get("joint"), value=s["deviation"], unit=s["unit"],
                                   template_text=s["text_template"]) for k, s in enumerate(coaching["strengths"])],
        drills=[PayloadDrill(key=d["key"], title=d["title"], how=d["how"]) for d in coaching["drills"]],
    )


def build_request_body(payload: LlmPayload, cfg: LlmConfig) -> dict:
    """Anthropic Messages API body: text-only content + forced tool use for structured JSON."""
    return {"model": cfg.model, "max_tokens": cfg.max_tokens, "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": [{"type": "text", "text": payload.model_dump_json()}]}],
            "tools": [TOOL], "tool_choice": {"type": "tool", "name": "submit_coaching"}}


_NUM = re.compile(r"\d+(?:\.\d+)?")


def _numbers(text: str) -> set[str]:
    return {n.rstrip("0").rstrip(".") if "." in n else n for n in _NUM.findall(text)}


def _numbers_ok(new: str, source: str) -> bool:
    """Every number in the rewrite must match a number in the source text (rounding to 0.5 tolerated)."""
    src = [float(x) for x in _numbers(source)]
    return all(any(abs(float(n) - v) <= 0.5 for v in src) for n in _numbers(new))


def parse_reply(data: dict) -> LlmReply:
    """Extract and validate the structured reply (tool_use block, or a JSON text block as a fallback)."""
    blocks = data.get("content") or []
    for b in blocks:
        if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "submit_coaching":
            return LlmReply.model_validate(b.get("input") or {})
    for b in blocks:
        if isinstance(b, dict) and b.get("type") == "text":
            txt = b.get("text", "")
            m = re.search(r"\{.*\}", txt, re.S)
            if m:
                return LlmReply.model_validate(json.loads(m.group(0)))
    raise ValueError("no structured reply in response")


def apply_reply(coaching: dict, reply: LlmReply, payload_text: str) -> dict:
    """Merge a validated reply into a copy of the rule-based coaching (per-item number checks)."""
    out = copy.deepcopy(coaching)
    by_rank = {r.rank: r.text.strip() for r in reply.issues}
    accepted = 0
    for it in out["issues"]:
        new = by_rank.get(it["rank"])
        if new and _numbers_ok(new, it["text_template"]):
            it["text_coaching"] = new
            it["text"] = new
            accepted += 1
    by_idx = {r.index: r.text.strip() for r in reply.strengths}
    for k, s in enumerate(out["strengths"]):
        new = by_idx.get(k)
        if new and _numbers_ok(new, s["text_template"]):
            s["text_coaching"] = new
            s["text"] = new
    if _numbers_ok(reply.summary, payload_text):
        out["summary"] = reply.summary.strip()[:600]
    by_key = {d.key: d.how.strip() for d in reply.drills}
    for d in out["drills"]:
        new = by_key.get(d["key"])
        if new and _numbers_ok(new, d["how"] + " " + d["reps"]):
            d["how"] = new[:400]
    out["text_source"] = "llm"
    out["llm_items_accepted"] = accepted
    return out


def rewrite_with_llm(coaching: dict, payload: LlmPayload, cfg: LlmConfig, transport=None) -> tuple[dict, str, str | None]:
    """Call the Messages API; return (coaching, llm_status, error). Never raises.

    ``transport`` lets tests inject ``httpx.MockTransport`` so no real network call happens.
    """
    if llm_status_for(cfg) != "pending":
        return coaching, llm_status_for(cfg), None
    import httpx

    body = build_request_body(payload, cfg)
    headers = {"x-api-key": cfg.api_key or "", "anthropic-version": "2023-06-01", "content-type": "application/json"}
    err: str | None = None
    for attempt in range(cfg.retries + 1):
        try:
            with httpx.Client(base_url=cfg.base_url, timeout=cfg.timeout_s, transport=transport) as client:
                r = client.post("/v1/messages", json=body, headers=headers)
            if r.status_code in (429, 500, 502, 503, 504, 529) and attempt < cfg.retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            if r.status_code != 200:
                err = f"http_{r.status_code}"
                break
            reply = parse_reply(r.json())
            out = apply_reply(coaching, reply, body["messages"][0]["content"][0]["text"])
            return out, "ok", None
        except (httpx.HTTPError, ValueError, ValidationError, KeyError, TypeError) as exc:
            err = type(exc).__name__
            if isinstance(exc, httpx.HTTPError) and attempt < cfg.retries:
                continue
            break
    log.warning("llm_fallback", extra={"reason": err})
    return coaching, "failed", err


def payload_dict(payload: LlmPayload) -> dict[str, Any]:
    """Convenience for tests/docs: the payload as a plain dict."""
    return json.loads(payload.model_dump_json())
