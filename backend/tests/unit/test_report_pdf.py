"""UT-PDF-01: the report is vector-only (zero raster images) and carries the privacy footer."""

import io
import re
import zlib

from pypdf import PdfReader

from dancecoach import synthetic
from dancecoach.pipeline import analyse_poses, pose_snapshots
from dancecoach.preprocess import preprocess
from dancecoach.report_pdf import build_report


def _results():
    ref = synthetic.routine_sequence("demo-step-touch", duration_s=8)
    base = synthetic.ROUTINES["demo-step-touch"]["motion"]
    bad = synthetic.generate(lambda t: {**base(t), "l_el": 150.0} if 3.0 <= t <= 5.0 else base(t), 8)
    c = analyse_poses(bad, ref, ref_bpm=110, full=True)
    u = preprocess(bad)
    snaps = pose_snapshots(u.xyz, u.valid, c.ref_xyz, c.ref_valid, c.timeline, u.fps)
    metrics = [{"key": m.key, "label": m.key.title(), "score": m.score, "weight": m.weight} for m in c.metrics]
    joints = [{"joint": j, "mean_dev_deg": s.mean_dev, "max_dev_deg": s.max_dev, "pct_yellow": s.pct_yellow,
               "pct_red": s.pct_red, "severity": "major" if s.mean_dev > 22 else "minor" if s.mean_dev > 10 else "good"}
              for j, s in c.posture.joint_stats.items()]
    res = {"session": {"difficulty": "intermediate", "video_duration_s": 8.0, "finished_at": "2026-12-11T10:00:00Z",
                       "scoring_version": "v2-3b", "routine": {"title": "Step touch", "style": "pop", "bpm": 110}},
           "scores": {"overall": {"score": c.overall}, "metrics": metrics}, "joints": joints,
           "coaching": c.coaching, "warnings": [{"message": "Demo warning"}], "disclaimer": "Similarity, not quality."}
    return res, snaps


def test_pdf_has_zero_raster_images():
    res, snaps = _results()
    assert snaps and snaps[0]["learner"]
    pdf = build_report(res, snaps, privacy={"video_deleted_at": "2026-12-11T10:00:00Z", "retained": False})
    assert pdf.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(pdf))
    assert len(reader.pages) >= 1
    for page in reader.pages:
        xobjs = (page.get("/Resources") or {}).get("/XObject") or {}
        for name in xobjs:
            assert xobjs[name].get_object().get("/Subtype") != "/Image", name
        content = page.get_contents().get_data() if page.get_contents() else b""
        assert not re.search(rb"(^|\s)BI\s", content)  # no inline images either
    # raw scan of every object and every (decompressed) stream
    assert b"/Subtype /Image" not in pdf and b"/Subtype/Image" not in pdf
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf, re.S):
        try:
            data = zlib.decompress(m.group(1))
        except zlib.error:
            data = m.group(1)
        assert b"/Subtype /Image" not in data and b"/Image" not in data
    text = "".join(p.extract_text() for p in reader.pages)
    assert "Video processed locally and deleted".lower() in text.lower() and "Ranked issues" in text
    assert "elbow" in text.lower()


def test_pdf_retained_footer_and_minimal_input():
    res, _ = _results()
    res["coaching"] = None
    pdf = build_report(res, [], privacy={"retained": True})
    text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)
    assert "retained" in text and b"/Subtype /Image" not in pdf
