# DanceCoach AI: Phase 3A, MVP Implementation

**Date:** 11 Dec 2026 (IST) · **Scope:** pose extraction, preprocessing, posture (angle) score, side-by-side skeleton video, FastAPI backend with background jobs, minimal upload/results UI, real tests and benchmark.

> **Number honesty.** Every number in this report was produced by a command run on the box on 11 Dec 2026 and can be reproduced with the commands in "How to test". Box CPU numbers are **not** Shreesh's laptop numbers. Thresholds are still `PLACEHOLDER`.

## Goal
Deliver a runnable end-to-end MVP: upload a video → validate → MediaPipe pose (33 landmarks) → normalise/smooth/resample → joint-angle posture score with difficulty modes → side-by-side skeleton video → results page, with the upload deleted after analysis unless the user opts in.

## Assumptions (defaults chosen, rule 2.6)
| # | Assumption | Why |
|---|---|---|
| C1 | Python **3.12** for the venv (box: CPython 3.12.16 via `uv`). | Most widely supported by MediaPipe wheels on Windows; box system Python is 3.13. |
| C2 | **MediaPipe 1.3.0** installed cleanly; it exposes only the **Tasks API** (`mp.solutions` is gone), so `PoseLandmarker` (VIDEO mode) is used, as decided in D12. Model `pose_landmarker_lite.task` (float16, 5,777,746 bytes, sha256 `59929e1d…574a`). | Matches design D12; lite is fastest on CPU. |
| C3 | MediaPipe pulls **opencv-contrib-python 5.1.0.95**, so that is the only OpenCV pinned (installing `opencv-python-headless` alongside it conflicts). | Avoid two OpenCV builds in one venv. |
| C4 | **Alignment in 3A = uniform time scaling** (reference stretched to learner length). DTW replaces it in 3B. | Spec puts DTW in 3B. Consequence: a learner who is late/early is penalised in posture until 3B. |
| C5 | Pipeline FPS = **15** (design B6), not 30. Configurable via `TARGET_FPS`. | Design decision; the 3A brief mentioned 30. |
| C6 | Endpoints follow the **Phase 2 contract** (`/api/v1/analysis…`, status `done`) and the brief's `/api/v1/sessions…` paths are provided as **aliases**. | Design is the approved contract; aliases keep the brief's paths working. |
| C7 | Side-by-side layout follows Phase 2 N5: **learner left, reference right** (brief said the reverse). | Approved design; one-line change in `renderer.py` if Shreesh prefers the other order. |
| C8 | Colours use the Phase 2 tokens (`#0B1026` base, `#141B3D` surface, purple `#7C3AED`, pink `#FF5CA8`, teal `#2DD4BF`) rather than the slightly different hex values in the 3A brief. | Phase 2 tokens have computed contrast ratios. |
| C9 | Only the **posture** and **overall** `metric_scores` rows are written in 3A (overall = posture, weight renormalised to 1.0). The schema's `reason_code` CHECK has no "not implemented" value, so unimplemented metrics are simply absent; the UI shows "Coming in Phase 3B". | Keeps the DB schema unchanged (design B3). |
| C10 | Reference routines in 3A are **3 synthetic demo routines** (procedural 2D stick-figure motion → 33 landmarks), clearly labelled synthetic. | MVP works with no copyrighted AIST++ video. |
| C11 | One in-process **worker thread** (not a process pool). | Avoids Windows `spawn` issues; MediaPipe/OpenCV release the GIL. Interface allows swapping later. |

## Plan (as executed)
1. Venv + pinned deps, check MediaPipe API, download model. 2. Pure pipeline package `dancecoach/`. 3. App layer (`app/`): settings, JSON logging, error catalogue, DB from the Phase 2 DDL, storage, worker, routers. 4. Tests + real clip. 5. Frontend. 6. Benchmark. 7. Docs.

## Folder tree (Phase 3A)
```text
dancecoach-ai/
├── README.md  .gitignore  .env.example  MASTER_PROMPT.md
├── backend/
│   ├── requirements.txt  requirements-dev.txt  pytest.ini
│   ├── app/                         # FastAPI web layer
│   │   ├── main.py                  # create_app() factory, lifespan: schema, seed, recovery, worker
│   │   ├── context.py               # AppContext (settings, engine, storage, queue, extractor factory)
│   │   ├── schemas.py               # Pydantic v2 models
│   │   ├── core/config.py  core/errors.py  core/logging_setup.py
│   │   ├── db/base.py  db/models.py  db/schema.sql   # 7 tables, DDL copied from Phase 2
│   │   ├── services/storage_service.py  services/seed_service.py
│   │   ├── workers/job_queue.py  workers/analysis_worker.py
│   │   └── api/v1/deps.py health.py meta.py routines.py analysis.py
│   ├── dancecoach/                  # pure pipeline (never imports app)
│   │   ├── config.py  skeleton.py  pose_types.py  errors.py  synthetic.py
│   │   ├── validation.py            # (brief: validator.py)
│   │   ├── pose_extractor.py  preprocess.py  pipeline.py   # (brief: runner.py = pipeline.py + workers/analysis_worker.py)
│   │   ├── metrics/posture.py  metrics/overall.py
│   │   └── visualize/draw.py  visualize/renderer.py         # (brief: visualize.py)
│   ├── scripts/ download_pose_model.py  build_reference_library.py  benchmark.py
│   │            fetch_test_media.py  make_synthetic_clips.py
│   └── tests/ unit/  integration/  sanity/  security/  conftest.py
│              benchmark_media/      # downloaded/generated clips (gitignored)
├── frontend/  package.json  vite.config.js  index.html
│   └── src/ main.jsx  App.jsx  api/client.js  theme/tokens.css
│            components/ ErrorBanner.jsx ScoreGauge.jsx JointBreakdown.jsx
│            pages/ Landing.jsx Analyse.jsx Results.jsx
├── models/pose_landmarker_lite.task # downloaded, gitignored
├── data/                            # runtime: db/, tmp_uploads/, retained/, results/, references/ (gitignored)
├── docs/ phase1-analysis.md  phase2-design.md  phase3a-mvp-report.md  diagrams/
└── private/ decision.md  flow.md    # gitignored, never committed
```
Mapping to the brief's names: `app/pipeline/validator.py → dancecoach/validation.py`, `visualize.py → dancecoach/visualize/`, `runner.py → dancecoach/pipeline.py` (stages) + `app/workers/analysis_worker.py` (DB + guaranteed deletion). The design's `dancecoach/` package keeps the pipeline testable without FastAPI (UT-ARCH-01 enforces it). Repositories are inlined in routers/worker for 3A (only ~6 queries); split out in 3C when auth/progress add more.

## What was built
**Pipeline (`backend/dancecoach/`)**
- `validation.py`: container sniffed from **magic bytes** (MP4/MOV `ftyp`, AVI `RIFF…AVI`, WebM EBML doctype) so a renamed `.exe`/text file is rejected; OpenCV probe (fps, frames, size; frame counting fallback for WebM); too short/long; unreadable; median luma on 30 sampled frames; person check on the same samples with MediaPipe IMAGE mode; decision table LOW_LIGHT fail / NO_PERSON_DETECTED / LOW_LIGHT warning.
- `pose_extractor.py`: Tasks `PoseLandmarker` VIDEO mode, 33 × (x, y, z, visibility) per frame, NaN for no-detection frames, FPS cap (`MAX_EXTRACT_FPS=30`), context manager that closes native handles (without `close()` MediaPipe 1.3.0 crashed at interpreter exit on the box). JSON pose format `dancecoach.pose.v1` for references and deterministic tests.
- `preprocess.py`: aspect correction (x·W/H), visibility threshold 0.5, linear gap fill ≤ 0.5 s (longer gaps stay flagged), hip-midpoint centring per frame, **sequence-median** torso scaling, Savitzky–Golay (window 9, order 2, shrinks to the largest odd window that fits each valid run, skipped if too short), linear resample to 15 FPS, `mirror_lr`.
- `skeleton.py` + `metrics/posture.py`: 9 joints (signed spine lean; shoulders, elbows, hips, knees as 3-point 2D angles); piecewise-linear sub-score (formula in README); per-joint mean/max deviation, %yellow, %red; `INSUFFICIENT_LANDMARKS` if < 20 % valid joint-frames. `metrics/overall.py`: renormalised weights (25/20/20/15/20 defaults).
- Warnings: `LOW_LIGHT`, `LOW_DETECTION_RATE` (< 80 % frames), `PARTIAL_BODY`, `LENGTH_RATIO_EXTREME` (learner/ref length outside 0.5–2), `MIRRORED_SUSPECTED` (mirrored learner scores ≥ 15 points better).
- `visualize/`: dark-navy side-by-side render (learner left with joints coloured **and shaped** ● / ▲ / ■ by severity, reference right in teal), OpenCV mp4v then **ffmpeg libx264 yuv420p +faststart** (system ffmpeg → `imageio-ffmpeg` bundled binary fallback → mpeg4 with a logged warning). Skeleton only, no camera pixels.
- `synthetic.py`: 2D forward-kinematics dancer and 3 demo routines.

**Backend (`backend/app/`)**: settings from `.env` (`AUTH_MODE=off`, limits 200 MB / 3–120 s / mp4 mov avi webm), JSON logs (no filenames/bodies), single error catalogue + envelope `{"error":{code,status,message,hint,details,request_id}}`, schema created from the exact Phase 2 DDL (all CHECKs, FKs, `PRAGMA foreign_keys/WAL/busy_timeout`), demo guest + demo routines seeded at startup, streamed upload with size guard, startup recovery (processing → `SERVER_RESTARTED`, orphan temp files removed), worker with **`finally` cleanup** (upload deleted unless `done` and `retain_video`; `video_deleted_at` recorded).

Endpoints: `GET /api/v1/health`, `GET /health/ready` (DB, model file, ffmpeg, disk, worker; 503 `NOT_READY`), `GET /meta`, `GET /routines`, `GET /routines/{id}`, `POST /analysis` (202), `GET /analysis/{id}/status`, `GET /analysis/{id}/results`, `GET /analysis/{id}/media/{kind}` (Range → 206). Aliases: `POST /sessions`, `GET /sessions/{id}` (status + results), `GET /sessions/{id}/videos/{kind}`. OpenAPI at `/docs`.

**Frontend (`frontend/`)**: React 19 + Vite 8 + Tailwind 4 + Recharts 2, self-hosted fonts (no Google Fonts call). Analyse page: routine cards (radio group), drag-and-drop upload with client-side extension/size checks, difficulty, mirror, **retain toggle off by default with privacy note**, required consent, progress bar with stage labels (polls status). Results page: overall gauge, posture card, placeholder cards for 3B metrics, warnings, side-by-side video player, per-joint bar chart + accessible table (shape + word, not colour only), disclaimer and deletion notice. Error banners for no person, low light, too short/long, unsupported format, too large, unreadable. Results page is code-split.

## Measured results

### Tests (box, 11 Dec 2026)
| Run | Command | Result |
|---|---|---|
| Full suite with model + real clip present | `python -m pytest -q` (in `backend/`) | **103 passed, 0 failed, 0 skipped**, 1 warning (Starlette's `httpx` TestClient deprecation notice), 23.1 s |
| Same, without `tests/benchmark_media/` | same | **99 passed, 4 skipped** (real-clip tests skip cleanly), 10.3 s |
| Lint | `ruff check --select E,F,W --line-length 130 app dancecoach scripts tests` | All checks passed |
| Frontend | `npm run build` | **Success**, Vite 8.4.2; JS 272.6 kB main (87.0 kB gzip) + 387.2 kB Results chunk (103.2 kB gzip); no warnings after code-splitting |

Tests per file: unit/test_metrics 33, sanity/test_sanity 15, integration/test_api 13, unit/test_preprocess 11, unit/test_validation 9, integration/test_schema 7, unit/test_skeleton_angles 6, unit/test_pose_extractor 3, unit/test_visualize 2, unit/test_architecture 2, security/test_paths 2.

Coverage of the brief's list: angle maths 0°/45°/90°/180° + zero-length NaN (UT-ANG-01); translation + scale invariance, hip at origin, torso = 1 (UT-NORM-01); mirror twice = identity (UT-NORM-02); Savitzky-Golay jitter reduction + short-clip fallback (UT-SMOOTH-01); short gap filled / long gap flagged (UT-GAP-01); resample counts for 30→15, 25→15, 60→30, 24→30 (UT-RESAMP-01); posture bounds on 20 random cases incl. NaNs (UT-MET-BND-01); `beginner ≥ intermediate ≥ pro` for 6 error sizes (UT-MET-DIF-01); validator cases: renamed exe/text as .mp4, too short, too long, corrupt, dark/bright luma, decision table, blank video → NO_PERSON_DETECTED, dark blank → LOW_LIGHT; API: upload → 202 → poll → done → upload gone + `video_deleted_at` set, retain opt-in keeps file, 415/413/422 errors leave nothing on disk, consent/unknown routine/invalid difficulty, 429 second job, 409 not-ready, failure and injected exception still delete the upload, 503 readiness without model, real-model blank video → NO_PERSON_DETECTED, real dark clip → LOW_LIGHT (fail or warning per table), real clip full run; schema CHECK/FK/cascade/restrict (IT-DB-01); path safety (SEC-01).

### Sanity values (printed by `python -m pytest -s tests/sanity`)
| Case | Overall (= posture), intermediate |
|---|---|
| Each synthetic routine vs itself (×3) | 100.0, 100.0, 100.0 |
| step-touch with Gaussian jitter σ = 0.003 image heights vs clean | 100.0 |
| Mirrored vs original: step-touch / squat-reach / arm-waves | 80.27 / 65.56 / 73.57 (all raised `MIRRORED_SUSPECTED`) |
| Different synthetic routines (6 ordered pairs) | 62.97 – 69.78 |
| Real clip (MediaPipe, 8 s CC BY-SA clip) vs itself | 100.0 |
| Real clip mirrored vs itself | 65.77 |
| Real clip vs synthetic squat-reach | 53.56 |

Interpretation: identical ≈ 100 and mirrored/different are clearly lower, as required. "Clearly different" moves still score 53–70, **not near 0**, because the bands are lenient and many joints (hips, knees in arm-only moves) agree. Calibration is a 3B task.

### Performance (PERF-01) — **box CPU, not Shreesh's laptop**
`python scripts/benchmark.py --runs 3` on `oroko.mp4` (60.06 s, 29.98 FPS, 1,801 frames, 480×848, H.264), model lite, Python 3.12.16, **Intel Xeon (8 logical cores), Linux 6.18, no GPU used**.

| Run | Pose extraction | Extraction FPS | Validation | Preprocess | Metrics | Render + H.264 | Total |
|---|---|---|---|---|---|---|---|
| 1 | 21.03 s | 85.6 | 1.71 s | 0.12 s | 0.006 s | 6.93 s | 29.80 s |
| 2 | 20.56 s | 87.6 | 1.27 s | 0.14 s | 0.007 s | 6.88 s | 28.86 s |
| 3 | 20.53 s | 87.7 | 1.36 s | 0.12 s | 0.006 s | 6.89 s | 28.91 s |
| **Median** | | **87.6 FPS** | | | | | **28.9 s per minute of video** |

On Shreesh's ASUS laptop: **not measured yet** (PLACEHOLDER). Run the same command there and record it; MediaPipe Python on Windows runs on CPU, so the RTX 4050 is not used by this pipeline.

## How to test

### Windows PowerShell (ASUS laptop)
```powershell
cd C:\Users\ASUS\dancecoach-ai\backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python scripts\download_pose_model.py
python scripts\build_reference_library.py --demo
python -m pytest -q                                   # expect all pass; real-clip tests skip until next 2 lines
python scripts\fetch_test_media.py
python scripts\make_synthetic_clips.py
python -m pytest -q -s tests\sanity                   # prints sanity values
python scripts\benchmark.py --runs 3                  # laptop CPU numbers
uvicorn app.main:create_app --factory --port 8000     # API docs: http://127.0.0.1:8000/docs
```
New terminal:
```powershell
cd C:\Users\ASUS\dancecoach-ai\frontend
npm install
npm run build        # should succeed
npm run dev          # open http://localhost:5173
```

### Manual checklist for Shreesh
1. Open http://localhost:5173 → Analyse. Three "Demo … (synthetic)" routines appear.
2. Record a 5–15 s clip of yourself (whole body, facing the camera), upload, tick consent, Start. The progress bar moves through stages and lands on Results.
3. Results shows a gauge, the posture card, the side-by-side skeleton video (plays in the browser), and the joint table.
4. Check `backend\..\data\tmp_uploads\` is empty afterwards (video deleted). Repeat with "Keep my video" ticked: the file is in `data\retained\<id>\`.
5. Try a 1-second clip (Video too short), a `.mkv` (Unsupported format), a video of an empty room (No person detected), and a very dark clip (Video too dark).
6. Optional: `curl.exe http://127.0.0.1:8000/api/v1/health/ready` → `"status":"ready"`.

## Self-review / Known issues (carry into 3B)
1. **No DTW yet**: uniform time scaling penalises timing offsets as posture errors (e.g. the API test needed the fake learner to be the same 12 s length as the reference to get 100). Fixed by the 3B aligner.
2. **Bands are lenient/uncalibrated**: different moves score 53–70, not low. Calibrate with ROB-01 and a few real recordings; consider a stricter curve.
3. **Demo references are synthetic stick-figure motion**, not professional dancers. Comparing a real person with them gives low-ish, not very meaningful scores. Next: ingest Shreesh's own licensed clips with `build_reference_library.py --folder`.
4. 2D angles only: camera angle and body rotation change angles (BODY_ROTATED warning not implemented yet).
5. Person check samples 30 frames in IMAGE mode, then full VIDEO-mode extraction runs; the dark real clip may pass or fail depending on the PLACEHOLDER thresholds (the test accepts either per the decision table).
6. Worker is a thread in the API process; a crash of the native library would take down the API (recovery marks the job `SERVER_RESTARTED` on restart). Process isolation is a 3B/3C option.
7. Media URLs are unsigned in 3A (`AUTH_MODE=off`); signed `?st=` tokens arrive with auth (3B/3C).
8. `GET /routines/{id}/preview`, `/meta/scoring`, history, delete endpoints and the ghost overlay are not in 3A (per design phase tags).
9. Windows-specific items not yet verified on a real Windows machine: MediaPipe 1.3.0 wheel for Windows/Python 3.12, `imageio-ffmpeg` binary, SQLite JSON1 (`json_valid` CHECKs) in the Windows Python build. **VERIFY** on the laptop (WIN-01).
10. UI was build-checked and the Vite → backend proxy was checked with `curl`, but not clicked through in a real browser on the box (no browser there). UI-01/UI-02 manual checks are on Shreesh's checklist.
11. Starlette prints a deprecation warning about `httpx` in the TestClient; harmless now, revisit when upgrading.
