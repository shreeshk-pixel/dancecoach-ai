# DanceCoach AI: Phase 3B — DTW, all five metrics, timeline, ghost overlay, results dashboard

**Date:** 11 Dec 2026 (IST) · **Scoring version:** `v2-3b`

> **Number honesty.** Every number below came from a command run on the box on 11 Dec 2026 (reproduce with "How to test"). Box CPU numbers are **not** laptop numbers. All thresholds are **PLACEHOLDER**: calibrated only on the synthetic sanity set, **not** validated against human ratings.

## Goal
Replace 3A's uniform time scaling with DTW alignment; compute Posture, Synchronization, Body movement, Rhythm and Balance (0–100) with configurable weights and difficulty modes; detect timestamped problem moments; render a ghost-overlay video next to the side-by-side one; and upgrade the Results page (gauge, five metric cards with formulas, video toggle + speed + A-B loop, clickable timeline, SVG body heatmap). Optional music upload on the Analyse page.

## Assumptions (defaults chosen)
| # | Assumption | Why |
|---|---|---|
| B1 | Default DTW = **exact DTW in a slanted Sakoe-Chiba band** (radius max(15 % of longer clip, 1 s)); `DTW_METHOD=fastdtw` optional. | Exact + deterministic; FastDTW is an approximation. See decision D20. |
| B2 | Sync lag is measured against the **tempo-normalised diagonal**; global tempo differences raise `TEMPO_MISMATCH` and are judged by Rhythm. | Avoids punishing one tempo difference twice. |
| B3 | Rhythm beat sources in order: uploaded music → video's own audio → routine-BPM grid (approximate, noted on the card) → *Not available* (`NO_MUSIC`, weight redistributed). | Never crash; the DB schema already defines `NO_MUSIC`/`MUSIC_UNREADABLE`. |
| B4 | `analysis_sessions.music_source` keeps the Phase 2 enum (`upload`/`none`); the source actually used is in `rhythm.detail.beat_source`. | No schema migration. |
| B5 | Problem moments are stored as `feedback` rows with `kind='issue'` (Phase 2 rule 1); `peak_s` is in `analysis.json`. | No schema change; 3C reuses the table. |
| B6 | Custom weights are a JSON form field (`weights`), validated and normalised. | Simple, testable; UI for editing weights is a 3C item. |
| B7 | Posture bands recalibrated to Beginner 15/30, Intermediate 10/22, Pro 6/15 deg (3A: 20/35, 15/30, 10/20). | 3A let different moves score 53–70. |

## Plan (as executed)
1. Deps (`librosa`, `fastdtw`, `soundfile`, `numba` pinned). 2. `aligner.py`. 3. `metrics/{synchronization,body_movement,rhythm,balance}.py`, `audio.py`, `timeline.py`, `preprocess` hip path. 4. Pipeline + ghost renderer. 5. Calibrate on synthetic set. 6. API/worker/meta. 7. Tests. 8. Frontend. 9. Benchmark. 10. Docs.

## What was built
**Pipeline (`backend/dancecoach/`)**
- `aligner.py`: features = 12 key landmarks × (x, y), cost = RMS landmark distance (torso units), numba-compiled banded DTW + backtrack, `fastdtw` mode; returns warping path, total/normalised distance, `ref_index` per learner frame, local lag + raw lag (s), mean/median/max lag, tempo ratio, band radius, band-hit ratio.
- `metrics/synchronization.py`, `body_movement.py`, `rhythm.py`, `balance.py` (formulas in docstrings, README and `/meta/scoring`); `metrics/posture.py` unchanged, now fed DTW-aligned reference angles.
- `audio.py`: ffmpeg → mono 22.05 kHz WAV → `librosa.onset.onset_strength` → `librosa.beat.beat_track`; silent/missing audio → `None`.
- `timeline.py`: top-8 problem windows (`start_s, end_s, peak_s, ref_peak_s, worst_joint, error_deg, lag_ms, metric, severity, text`).
- `config.py`: per-difficulty `Tolerance`, `ramp()`, `normalise_weights()`, DTW settings. `preprocess.py`: `hip_path` (un-centred hip trajectory for balance/rhythm).
- `visualize/renderer.py`: `render_ghost_overlay()` (pink learner with green/yellow/red joints + translucent teal reference, dark navy canvas, H.264), shared `_encode_h264()`; side-by-side now uses the DTW-aligned reference.
- `pipeline.py`: `compare_poses()` → all five metrics, mirror check via a second DTW, `TEMPO_MISMATCH`, timeline; new `alignment` stage; `analysis.json` gains alignment summary, lag, chart series, beats, peaks, timeline.

**App (`backend/app/`)**: `POST /analysis` accepts `music`, `music_source`, `weights` (new error `MUSIC_SOURCE_UNAVAILABLE`); music saved in the same temp folder and deleted with the video; worker persists 5 metrics + overall, `feedback` issues; results add `timeline`, `series`, `beats_s`, `velocity_peaks_s`, `alignment`, `media.ghost_overlay`; new `GET /analysis/{id}/data` (N4), `GET /meta/scoring` (M2); media kind `ghost_overlay` on `/analysis/{id}/media/ghost_overlay` and `/sessions/{id}/videos/ghost_overlay`; warnings `MUSIC_UNREADABLE`, `TEMPO_MISMATCH`.

**Frontend (`frontend/src/`)**: Analyse: optional music picker, new stage labels. Results: `ScoreGauge`, `MetricCard` ×5 (score bar, weight, detail chips, "How is this computed?" from `/meta/scoring`), `VideoPlayer` (Ghost overlay / Side-by-side, 0.25/0.5/0.75/1×, Set A/B loop), `ProblemTimeline` (Recharts error curve with yellow/red band lines, red/yellow windows, playhead, clickable markers + cards → loop moment ±0.5 s at 0.5×), `BodyHeatmap` (SVG body, joints coloured and shape-coded), `JointBreakdown`.

## Test results (box, 11 Dec 2026)
| Check | Command | Result |
|---|---|---|
| Unit + integration + sanity + robustness + security | `python -m pytest -q` | **157 passed, 0 failed, 0 skipped** (36 s); 1 harmless Starlette/httpx deprecation warning |
| Lint | `ruff check --select E,F,W --line-length 130 app dancecoach scripts tests` | All checks passed |
| Frontend build | `npm run build` | ✓ built, no errors (Results chunk 409.7 kB / 109.4 kB gzip) |

New test files: `tests/unit/test_phase3b.py` (33 tests: DTW exact + fastdtw identity/monotone path/known 0.4 s shift recovery/time-stretch/band; each metric; random bounds; weights; difficulty ordering on all 5 metrics; audio-less fallback; silent/no-audio/unreadable music; librosa on click track (120 BPM ±5 %) and from a muxed video audio track; timeline injection; ghost overlay decode + teal pixels), `tests/integration/test_api_phase3b.py` (4), `tests/sanity/test_robustness.py` (8), extended `test_sanity.py`, updated `test_api.py` and `test_metrics.py` (band values) for intentional 3B changes.

### Sanity (synthetic routines, intermediate, rhythm from routine BPM grid; `pytest -s tests/sanity`)
| Case | Overall | Notes |
|---|---|---|
| Identical vs itself (3 routines) | **100.0, 100.0, 100.0** | all five metrics 100 |
| + landmark jitter σ=0.003 | 99.4 | |
| Time-stretched ×1.25 faster | **94.84 / 93.42 / 92.00** | posture ≥ 99.95, sync 100; rhythm 46.8–67.9 because the BPM grid is not sped up; `TEMPO_MISMATCH` warning |
| Time-stretched ×0.8 slower | **94.14 / 91.91 / 92.77** | same pattern |
| ×1.25 with sped-up music (beats ×1.25) | 99.65 / 97.81 / 99.97 | the "whole video sped up" case |
| Mirrored | **82.02 (arm waves), 88.72 (step touch), 65.10 (squat reach)** | all with `MIRRORED_SUSPECTED`; symmetric routines' mirror = same move half a cycle later, so only Sync drops (43–50) |
| Different moves (6 pairs) | **47.87 – 60.24** | posture 51.1–60.9 (3A: 53.6–69.8 overall) |
| Real clip (real_8s.mp4, MediaPipe) | self **100.0**, mirrored **54.94**, vs synthetic squat demo **31.04** | |

### Robustness (simulated on synthetic landmarks, not real recordings; reference = step touch; different move = 49.99)
| ROB | Perturbation | Overall |
|---|---|---|
| 01 low light | jitter σ=0.006 + random visibility 0.35–0.95 (~25 % below cut-off) | 98.67 |
| 02 occlusion | right arm NaN in blocks, 15 % / 30 % of frames | 99.14 / 97.98 |
| 03 camera distance | scale ×0.5 / ×1.6 + off-centre | 99.97 / 100.0 |
| 04 body proportions | limbs ×1.2; limbs ×0.85 + torso ×1.1; torso ×0.8 | 96.55 / 96.16 / 94.30 (sync drops to 78.8–84.2: DTW cost uses torso-scaled coordinates) |
The real dark clip test (LOW_LIGHT failure or warning) still passes; real-world robustness on Shreesh's own recordings is still to be measured.

### Performance (box CPU: Intel Xeon, 8 logical cores, Linux; lite model; 2 runs each, median)
| Video | Pose FPS | End-to-end per run | **s per minute of video** | Stage medians |
|---|---|---|---|---|
| oroko.webm, 60.06 s, has audio (beats from video audio) | **89.6** | 33.1–34.8 s | **33.9** | extract ≈ 20.8 s, audio 0.3–1.5 s, DTW + 5 metrics + timeline 0.02 s, rendering both videos ≈ 10.3 s |
| oroko.mp4, 60.06 s, no audio (BPM fallback) | **85.5** | 33.0–34.2 s | **33.5** | extract ≈ 21.1 s, DTW + metrics 0.02–0.18 s, rendering ≈ 10.7 s |
3A was 28.9 s/min; the +≈5 s is mostly the second (ghost) video render. Laptop numbers: run `benchmark.py` on Windows.

## How to test (Windows PowerShell)
```powershell
cd C:\Users\ASUS\dancecoach-ai\backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt          # adds librosa, soundfile, numba, fastdtw
python -m pytest -q                           # expect 157 passed (real-clip tests skip if media absent)
python -m pytest -q -s tests\sanity           # prints SAN-xx / ROB-xx values
python scripts\benchmark.py --video tests\benchmark_media\oroko.webm --runs 2
uvicorn app.main:create_app --factory --port 8000
```
```powershell
cd C:\Users\ASUS\dancecoach-ai\frontend
npm install; npm run build; npm run dev       # http://localhost:5173
```
Manual checklist: (1) Analyse a clip with music → Rhythm card shows `beats: music_upload`. (2) No music, silent clip → Rhythm note "compared with a steady … BPM grid". (3) Toggle Ghost overlay / Side-by-side; try 0.25×–1×. (4) Click a problem moment → video jumps and loops at 0.5×; "✕" clears the loop; Set A / Set B makes a manual loop. (5) Hover/Tab the body heatmap joints. (6) "How is this computed?" opens the formula. (7) `data\tmp_uploads\` is empty after analysis (video and music deleted). (8) `curl.exe http://127.0.0.1:8000/api/v1/meta/scoring`.

## Self-review / Known issues (carry into 3C)
1. **Thresholds are PLACEHOLDER**, tuned only on 3 synthetic routines; no human-rating validation. Collect 5–10 rated real clips and recalibrate (ROB/HUM study).
2. **Mirrored symmetric moves** score 82–89 (only Sync drops) because mirror = half-cycle shift; the warning fires, but the score is not "low". Possible fix: penalise large constant lags more, or open-end DTW.
3. **Body proportions affect Sync** (78.8–84.2 in ROB-04) since the DTW cost uses torso-scaled coordinates; consider angle- or limb-direction-based DTW features.
4. **Rhythm fallback (BPM grid)** fits the phase to the learner, so it checks steady pulse, not alignment to the real song; beat tracking on real dance music is not yet evaluated, and speed peaks are a crude accent detector.
5. **Time-stretched clips** lose rhythm points against an un-stretched BPM grid (by design); the "sped-up music" case scores 97.8–99.97.
6. librosa 1.0.1 `beat_track(y=…)` returned no beats on a decoded click track in this environment; worked around by passing `onset_envelope`. **VERIFY** on Windows.
7. `numba`/`librosa`/`soundfile` wheels on Windows Python 3.12 not yet verified on the laptop (**VERIFY**, WIN-01). First DTW call JIT-compiles (cached afterwards).
8. Media URLs still unsigned (`AUTH_MODE=off`); signed tokens with JWT in 3C. `ghost_on_video` (overlay on real frames when retained) not built.
9. UI build-checked only; not clicked through in a real browser on the box (no browser). Custom weights have an API field but no UI editor yet.
10. Problem-moment text is a template; 3C feedback engine should rank/merge issues, add strengths and summary, and optionally rewrite via LLM (numbers only).
11. Rendering both videos is now ≈ 30 % of runtime; could render in one pass or on demand.

Say "continue" for Phase 3C (per Shreesh's instruction the team proceeds automatically).
