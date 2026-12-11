"""Privacy-preserving PDF report built ONLY from vector drawing operations (ReportLab).

Contents: dark header, overall + five metric score bars, radar chart of the metrics, per-joint error
bar chart, stick-figure comparison (learner vs reference) drawn from landmark numbers, ranked coaching
issues, strengths, drills, warnings, disclaimer and a privacy footer on every page.

There is deliberately no code path that draws an image: no ``drawImage``, no ``Image`` flowable,
no video frames, so the file contains zero image XObjects (checked by ``test_pdf_has_zero_raster_images``).
"""

from __future__ import annotations

import io
import math
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY, SURFACE = colors.HexColor("#0B1026"), colors.HexColor("#141B3D")
PINK, TEAL, PURPLE = colors.HexColor("#FF5CA8"), colors.HexColor("#2DD4BF"), colors.HexColor("#7C3AED")
OK, WARN, BAD = colors.HexColor("#16A34A"), colors.HexColor("#D97706"), colors.HexColor("#E11D48")
INK, MUTED, GRID = colors.HexColor("#111827"), colors.HexColor("#4B5563"), colors.HexColor("#D1D5DB")
LABELS = {"posture": "Posture", "synchronization": "Synchronization", "body_movement": "Body movement",
          "rhythm": "Rhythm", "balance": "Balance"}
BONES = [(11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24), (23, 24), (23, 25), (25, 27),
         (24, 26), (26, 28), (27, 31), (28, 32)]
VERTEX = {"left_shoulder": 11, "right_shoulder": 12, "left_elbow": 13, "right_elbow": 14, "left_hip": 23,
          "right_hip": 24, "left_knee": 25, "right_knee": 26}

H1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=13, textColor=PURPLE, spaceBefore=8, spaceAfter=4, keepWithNext=1)
BODY = ParagraphStyle("b", fontName="Helvetica", fontSize=9.5, leading=13, textColor=INK, alignment=TA_LEFT)
SMALL = ParagraphStyle("s", parent=BODY, fontSize=8, leading=10.5, textColor=MUTED)


def score_colour(v: float | None) -> colors.Color:
    if v is None:
        return GRID
    return OK if v >= 75 else WARN if v >= 50 else BAD


def _fmt(t: float) -> str:
    return f"{int(t // 60)}:{int(t % 60):02d}"


def score_bars(overall: float | None, metrics: list[dict], width: float = 170 * mm) -> Drawing:
    rows = [("Overall", overall, None)] + [(m["label"], m["score"], m.get("weight")) for m in metrics]
    h = 16 * len(rows) + 6
    d = Drawing(width, h)
    bar_x, bar_w = 120, width - 180
    for i, (label, v, w) in enumerate(rows):
        y = h - 16 * (i + 1)
        d.add(String(0, y + 3, label, fontName="Helvetica-Bold" if i == 0 else "Helvetica", fontSize=9, fillColor=INK))
        d.add(Rect(bar_x, y, bar_w, 10, fillColor=colors.HexColor("#EEF0F8"), strokeColor=None, rx=3, ry=3))
        if v is not None:
            d.add(Rect(bar_x, y, bar_w * max(0.0, min(100.0, v)) / 100, 10, fillColor=score_colour(v), strokeColor=None,
                       rx=3, ry=3))
        txt = "n/a" if v is None else f"{v:.1f}"
        if w is not None:
            txt += f"   (w {w * 100:.0f}%)"
        d.add(String(bar_x + bar_w + 6, y + 2, txt, fontName="Helvetica", fontSize=8.5, fillColor=INK))
    return d


def radar(metrics: list[dict], size: float = 72 * mm) -> Drawing:
    d = Drawing(size, size)
    cx, cy, r = size / 2, size / 2, size / 2 - 22
    n = len(metrics) or 1

    def pt(i: int, frac: float) -> tuple[float, float]:
        a = math.pi / 2 - 2 * math.pi * i / n
        return cx + r * frac * math.cos(a), cy + r * frac * math.sin(a)

    for ring in (0.25, 0.5, 0.75, 1.0):
        pts = [c for i in range(n) for c in pt(i, ring)]
        d.add(Polygon(pts, fillColor=None, strokeColor=GRID, strokeWidth=0.6))
    for i, m in enumerate(metrics):
        x, y = pt(i, 1.0)
        d.add(Line(cx, cy, x, y, strokeColor=GRID, strokeWidth=0.6))
        lx, ly = pt(i, 1.18)
        d.add(String(lx, ly - 3, LABELS.get(m["key"], m["key"]), fontName="Helvetica", fontSize=7, fillColor=MUTED,
                     textAnchor="middle"))
    vals = [c for i, m in enumerate(metrics) for c in pt(i, (m["score"] or 0) / 100)]
    if vals:
        d.add(Polygon(vals, fillColor=colors.Color(1, 0.36, 0.66, alpha=0.25), strokeColor=PINK, strokeWidth=1.5))
    return d


def joint_bars(joints: list[dict], width: float = 95 * mm) -> Drawing:
    js = sorted(joints, key=lambda j: -j["mean_dev_deg"])
    h = 13 * len(js) + 18
    d = Drawing(width, h)
    top = max([j["max_dev_deg"] for j in js] + [1.0])
    x0, w = 70, width - 110
    for i, j in enumerate(js):
        y = h - 13 * (i + 1) - 4
        d.add(String(0, y + 2, j["joint"].replace("_", " "), fontName="Helvetica", fontSize=7.5, fillColor=INK))
        col = {"good": OK, "minor": WARN, "major": BAD}.get(j["severity"], GRID)
        d.add(Rect(x0, y, w * j["mean_dev_deg"] / top, 8, fillColor=col, strokeColor=None))
        d.add(Line(x0 + w * j["max_dev_deg"] / top, y - 1, x0 + w * j["max_dev_deg"] / top, y + 9, strokeColor=INK,
                   strokeWidth=0.8))
        d.add(String(x0 + w + 4, y + 1, f"{j['mean_dev_deg']:.1f}°", fontName="Helvetica", fontSize=7.5, fillColor=INK))
    d.add(String(0, 2, "bar = mean |angle error|, tick = max (degrees)", fontName="Helvetica", fontSize=6.5, fillColor=MUTED))
    return d


def _figure(d: Drawing, pts: list, ox: float, oy: float, scale: float, colour, width: float, joint_cols: dict | None = None):
    def P(i):
        p = pts[i] if i < len(pts) else None
        return None if p is None else (ox + p[0] * scale, oy - p[1] * scale)  # y down in pose space

    for a, b in BONES:
        pa, pb = P(a), P(b)
        if pa and pb:
            d.add(Line(pa[0], pa[1], pb[0], pb[1], strokeColor=colour, strokeWidth=width, strokeLineCap=1))
    nose = P(0)
    if nose:
        d.add(Circle(nose[0], nose[1], 0.22 * scale, fillColor=None, strokeColor=colour, strokeWidth=width))
    for name, i in VERTEX.items():
        p = P(i)
        if p:
            fill = (joint_cols or {}).get(name, colour)
            d.add(Circle(p[0], p[1], 2.4, fillColor=fill, strokeColor=None))


def stick_comparison(snap: dict, joint_sev: dict[str, str], width: float = 170 * mm, height: float = 62 * mm) -> Drawing:
    """Learner (pink, joints coloured by severity) next to the DTW-aligned reference (teal), from numbers."""
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, fillColor=colors.HexColor("#F6F7FB"), strokeColor=GRID, rx=6, ry=6))
    scale = height / 4.6
    cols = {j: {"good": OK, "minor": WARN, "major": BAD}.get(s, PINK) for j, s in joint_sev.items()}
    for k, (key, colour, title) in enumerate((("learner", PINK, "You"), ("reference", TEAL, "Reference"))):
        pts = snap.get(key) or []
        cx = width * (0.25 + 0.5 * k)
        _figure(d, pts, cx, height * 0.52, scale, colour, 2.2, cols if key == "learner" else None)
        d.add(String(cx, 6, title, fontName="Helvetica-Bold", fontSize=8.5, fillColor=colour, textAnchor="middle"))
    label = f"at {_fmt(snap.get('t_s', 0))}"
    if snap.get("joint"):
        label += f" — focus: {snap['joint'].replace('_', ' ')}"
    d.add(String(8, height - 12, label, fontName="Helvetica", fontSize=8, fillColor=MUTED))
    return d


def _header_footer(privacy_line: str, generated: str):
    def draw(canvas, doc):
        w, h = A4
        canvas.saveState()
        canvas.setFillColor(NAVY)
        canvas.rect(0, h - 26 * mm, w, 26 * mm, stroke=0, fill=1)
        canvas.setFillColor(PINK)
        canvas.rect(0, h - 26 * mm, w, 1.4 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 18)
        canvas.drawString(15 * mm, h - 14 * mm, "DanceCoach AI")
        canvas.setFillColor(TEAL)
        canvas.setFont("Helvetica", 10)
        canvas.drawString(15 * mm, h - 20.5 * mm, "Practice report")
        canvas.setFillColor(colors.HexColor("#A3ABD1"))
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(w - 15 * mm, h - 14 * mm, generated)
        canvas.drawRightString(w - 15 * mm, h - 20.5 * mm, f"Page {doc.page}")
        canvas.setFillColor(SURFACE)
        canvas.rect(0, 0, w, 12 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor("#E8EAF6"))
        canvas.setFont("Helvetica", 7.5)
        canvas.drawString(15 * mm, 5 * mm, privacy_line)
        canvas.restoreState()
    return draw


def build_report(results: dict, snapshots: list[dict] | None = None, privacy: dict | None = None) -> bytes:
    """Render the report for one finished session's results dict (shape of GET /analysis/{id}/results)."""
    privacy = privacy or {}
    sess, scores = results["session"], results["scores"]
    metrics = scores["metrics"]
    overall = scores["overall"]["score"]
    coaching = results.get("coaching") or {}
    joints = results.get("joints") or []
    if privacy.get("retained"):
        pline = "Privacy: original video retained on this computer at your request (opt-in). This report contains no video frames."  # noqa: E501
    elif privacy.get("video_deleted_at"):
        pline = (f"Privacy: video processed locally and deleted ({privacy['video_deleted_at']} UTC). "
                 "Stick figures are drawn from landmark numbers; no video frames.")
    else:
        pline = "Privacy: video processed locally and deleted after analysis. No video frames in this report."
    generated = "Generated " + datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=32 * mm,
                            bottomMargin=18 * mm, title="DanceCoach AI practice report", author="DanceCoach AI",
                            subject="Dance practice report", creator="DanceCoach AI (ReportLab vector)")
    r = sess["routine"]
    story: list = []
    meta = (f"<b>Routine:</b> {escape(r['title'])} ({escape(r['style'])}{', %.0f BPM' % r['bpm'] if r.get('bpm') else ''})"
            f" &nbsp; <b>Difficulty:</b> {escape(sess['difficulty'])} &nbsp; <b>Clip:</b> "
            f"{(sess.get('video_duration_s') or 0):.1f} s &nbsp; <b>Analysed:</b> {escape(str(sess.get('finished_at') or ''))}"
            f" &nbsp; <b>Scoring:</b> {escape(sess.get('scoring_version') or '')}")
    story += [Paragraph(meta, BODY), Spacer(1, 4)]
    story += [Paragraph("Scores", H1), score_bars(overall, metrics)]
    sev = {j["joint"]: j["severity"] for j in joints}
    charts = Table([[radar(metrics), joint_bars(joints)]], colWidths=[78 * mm, 100 * mm])
    charts.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [Paragraph("Metric profile and joint errors", H1), charts]
    if coaching:
        src = "AI-rewritten (numbers only were sent)" if coaching.get("text_source") == "llm" else "Offline rule-based coaching"
        story += [Paragraph("Coaching summary", H1), Paragraph(escape(coaching.get("summary") or ""), BODY),
                  Paragraph(src, SMALL)]
    if snapshots:
        story.append(Paragraph("Pose comparison at the top problem moments", H1))
        for snap in snapshots[:3]:
            story += [stick_comparison(snap, sev), Spacer(1, 4)]
    issues = coaching.get("issues") or []
    if issues:
        rows = [[Paragraph("<b>#</b>", BODY), Paragraph("<b>When</b>", BODY), Paragraph("<b>Coaching cue</b>", BODY)]]
        for it in issues:
            col = "#E11D48" if it["severity"] == "major" else "#D97706"
            rows.append([Paragraph(f'<font color="{col}"><b>{it["rank"]}</b></font>', BODY),
                         Paragraph(f'{_fmt(it["start_s"])}–{_fmt(it["end_s"])}', BODY),
                         Paragraph(escape(it["text"]), BODY)])
        t = Table(rows, colWidths=[9 * mm, 22 * mm, 149 * mm], repeatRows=1)
        t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story += [Paragraph("Ranked issues", H1), t]
    if coaching.get("strengths"):
        story.append(KeepTogether([Paragraph("Strengths", H1)] +
                                  [Paragraph("+ " + escape(s["text"]), BODY) for s in coaching["strengths"]]))
    if coaching.get("drills"):
        story.append(Paragraph("Practice drills", H1))
        for dr in coaching["drills"]:
            story.append(Paragraph(f"<b>{escape(dr['title'])}</b> ({escape(dr.get('reps', ''))}): {escape(dr['how'])}", BODY))
    if results.get("warnings"):
        story.append(Paragraph("Warnings", H1))
        story += [Paragraph("! " + escape(w["message"]), BODY) for w in results["warnings"]]
    story += [Spacer(1, 8), Paragraph(escape(results.get("disclaimer") or ""), SMALL),
              Paragraph("Thresholds are PLACEHOLDER values calibrated on synthetic data only.", SMALL)]
    hf = _header_footer(pline, generated)
    doc.build(story, onFirstPage=hf, onLaterPages=hf)
    return buf.getvalue()
