# DanceCoach AI: Phase 3D — Stretch features (mistake classifier, badges, voice coaching, live webcam mode, style-classifier training)

**Date:** 11 Dec 2026 (IST) · **Scoring version:** `v2-3b` (unchanged) · **Mistakes version:** `mk-1` · **Badges version:** `bd-1`

> **Number honesty.** All test counts and timings below were produced on the box (CPU only) on 11 Dec 2026. The mistake-classifier "confidence" is a deterministic **rule-evidence strength**, not a calibrated probability. The style classifier has **only** been run on the tiny synthetic set (3 generated demo routines) — its 1.0 accuracy there proves the pipeline runs, it is **not** an accuracy result. **No AIST++ data is bundled and no model was trained on real data.** All new thresholds are **PLACEHOLDER**.

## Goal
Add the Phase 3D stretch features from the master prompt (section 5-D) on top of the passing 3A–3C build: an explainable mistake classifier, badges and streak achievements, voice coaching, a real-time webcam mode, and a style-classifier training script with a confusion matrix — all runnable, tested, private, and with no invented metrics.

## Assumptions (defaults chosen)
| # | Assumption | Why |
|---|---|---|
| D1 | The mistake classifier is **rule-based** (thresholds on numbers already measured), not a learned model. | No labelled mistake dataset exists; rules are explainable in a viva and every tag carries its evidence numbers. |
| D2 | Mistake confidence = `0.6·min(1, flagged_fraction/0.5) + 0.4·min(1, excess/red_edge)` (rule-specific variants for clip-level rules). | Deterministic and bounded to [0, 1]; labelled clearly as evidence strength. |
| D3 | Badges are **computed on every request** from finished sessions (no badge table). | Badges can never drift from history; no migration needed. |
| D4 | Live mode sends **JPEG frames over a WebSocket to the local backend** (default), or JSON landmarks if a client already runs pose estimation. Frames are decoded in memory, scored, and dropped; nothing is written to disk. | Keeps one pose model (Python MediaPipe) and avoids loading MediaPipe WASM/model files from a CDN in the browser. The backend runs on the same PC, so video never leaves the computer. |
| D5 | Live reference matching = search the reference frames within ±0.75 s of the expected time (reference loops) and pick the closest pose. | A cheap online stand-in for DTW (full DTW needs the whole clip). |
| D6 | WebSocket auth uses `?token=` (browsers cannot set headers on WebSockets); the same AUTH_MODE rules apply. | Standard pattern; known trade-off noted below. |
| D7 | Style classifier uses scikit-learn (already installed as a librosa dependency) with 52 hand-made window features; models `logreg` (default), `rf`, `mlp`. No PyTorch. | Installs fast on Windows; no multi-GB CUDA download; easy to explain. ST-GCN/LSTM is left as future work. |
| D8 | Voice coaching uses the browser's `speechSynthesis` only; button hidden when it is not available. | 100 % local; nothing is sent to a server. |

## Plan (as executed)
1. `dancecoach/mistakes.py` + wiring in `compare_poses` → `analysis.json.mistakes` → results API (`mistakes` + `coaching.mistakes`). 2. `badges_service.py` + `GET /progress/badges`. 3. `dancecoach/live.py` (pure scorer) + `WS /api/v1/live` + `landmarks_from_image`. 4. `scripts/train_style_classifier.py`. 5. Frontend: mistake pills + Read Aloud in `CoachingPanel`, badges grid on `Progress`, **Live Coach** tab on `/analyse`. 6. Tests. 7. Proxies (Vite `ws: true`, nginx Upgrade headers). 8. Docs.

## What was built

**Mistake classifier — `backend/dancecoach/mistakes.py`** (`classify_mistakes`, called from `compare_poses`). Ten deterministic tags:

| Code | Rule (all thresholds PLACEHOLDER) |
|---|---|
| `arm_under_extension` | elbow angle smaller than the reference by > yellow edge on ≥ 15 % of valid frames, in ≥ 1 episode ≥ 0.3 s |
| `elbow_drop` | shoulder (hip–shoulder–elbow) angle smaller than the reference by > yellow edge (arm lower), same frame rule |
| `shallow_bend` | knee straighter than the reference by > yellow edge **only where the reference knee is bent (< 160°)** |
| `knee_stiffness` | learner knee range of motion (p95–p5) < 50 % of the reference's, reference ROM ≥ 20° |
| `torso_lean` | \|learner lean\| − \|reference lean\| > yellow edge (frame rule) |
| `hip_sway` | Balance `hip_sway` > the difficulty's good edge |
| `timing_lag` | DTW local lag > `lag_s` good edge (learner late), frame rule |
| `tempo_rush` | local lag < −good edge, **or** tempo ratio < 0.85 |
| `off_beat_rhythm` | Rhythm score < 70; count = velocity peaks farther than the beat tolerance from every beat |
| `mirrored_orientation` | `MIRRORED_SUSPECTED` warning present |

Each item: `code, label, category, severity (minor/moderate/major), confidence, count (episodes), joints, frames_pct, episodes[≤3], evidence{raw numbers}, tip`. Items are sorted major→minor, then by confidence. Output is stored as `analysis.json["mistakes"]` and returned by `GET /analysis/{id}/results` as `mistakes` (full block) and `coaching.mistakes` (items).

**Badges — `backend/app/services/badges_service.py` + `GET /api/v1/progress/badges`.** 8 badges: `first_step`, `streak_3`, `streak_7`, `rhythm_master` (Rhythm ≥ 85), `posture_pro` (Posture ≥ 90), `balanced_dancer` (Balance ≥ 85), `all_rounder` (Overall ≥ 85), `pro_challenger` (a finished Pro session). Response: `earned[]` (with `earned_at` + the `session_id` that earned it), `locked[]` (with `progress` / `progress_pct`), `earned_count`, `total`, `streaks`. Unavailable metrics (null) never count. Uses the same acting-user rules as `/progress` (guest history never leaks into a signed-in user).

**Voice coaching — `frontend/src/components/CoachingPanel.jsx`.** "🔊 Read aloud / ■ Stop" button speaks the summary + top 3 ranked cues with `window.speechSynthesis` (prefers a local English voice, rate 0.95, cancels on unmount). Hidden if `speechSynthesis`/`SpeechSynthesisUtterance` is missing. Mistake tags appear as colour-coded pills (major red, moderate amber, minor blue) with the tip and rule-evidence % on hover.

**Live webcam mode — `WS /api/v1/live?routine_id=&difficulty=&mirror=&token=`** (`backend/app/api/v1/live.py`, pure scorer `backend/dancecoach/live.py`).
- Client messages: `{"type":"frame","image":<base64 JPEG / data URL>,"t_ms"}` (decoded with `cv2.imdecode` in memory, MediaPipe IMAGE mode in a worker thread, then `del`), `{"type":"landmarks","landmarks":[[x,y,z,vis]×33],"width","height","t_ms"}`, `reset`, `ping`.
- Server messages: `ready` (routine, reference frames/fps, band, privacy note), then per frame `{type:"score", frame_idx, t_ms, expected_ref_frame, ref_frame_idx, live_posture_score (0–100 or null), smoothed_score (EMA α 0.3), worst_joint, error_deg, signed_error_deg, joint_errors_deg, cue, person_detected}`.
- Score = mean of the same piecewise-linear posture sub-score as the offline metric (bounded [0, 100]) over joints valid in both frames (≥ 5 required, else `null` + "Step back…" cue).
- Errors: bad frame → `{"type":"error","code":"VALIDATION_ERROR"}` and the socket stays open; unknown/inactive routine → `ROUTINE_NOT_FOUND`, bad difficulty → `VALIDATION_ERROR`, bad/missing token (per AUTH_MODE) → `UNAUTHENTICATED`, each then closed with 1008. Message cap 2 M chars; images downscaled to ≤ 1280 px.
- Frontend **Live Coach** tab (`frontend/src/components/LiveCoach.jsx`): webcam → hidden `<canvas>` 320 px wide → JPEG q0.7 → WebSocket, ≤ 8 fps with one frame in flight (back-pressure); shows mirrored preview, live gauge (smoothed), this-frame score, worst joint + degrees and the cue. Clear messages for no camera / denied / no WebSocket / backend unreachable.
- Proxies: Vite `'/api': { target, ws: true }`; nginx `location /api/v1/live` with `Upgrade`/`Connection` headers.

**Style classifier — `backend/scripts/train_style_classifier.py`.** Sources: `--data-dir DIR/<style>/*.json` (DanceCoach pose files), `--aist-dir` (AIST++ 2D keypoint pickles, COCO-17 → MediaPipe-33 mapping, genre from file name; format **VERIFY**, untested on real files), `--synthetic N`. Features per 4 s window (half overlap): 9 joint angles × {mean, std, p10, p90, mean |angular velocity|} + speed mean/std/p90 + dominant movement frequency + hip-path std x/y + upper/lower speed ratio = **52**. Split is stratified **by sequence** (no clip leaks across train/test). Outputs `metrics.json`, `confusion_matrix.json`, `report.txt`, `model.joblib`.

**Dependencies:** no new installs. `scikit-learn==1.10.0` and `joblib==1.6.0` were already present (librosa dependencies) and are now pinned explicitly in `requirements.txt`.

## Test results (box, 11 Dec 2026)
| Check | Command | Result |
|---|---|---|
| Full suite | `python -m pytest -q` | **212 passed, 0 failed, 0 skipped** (64.5 s; 186 existing + 26 new); 1 harmless Starlette/httpx deprecation warning |
| Lint | `ruff check --select E,F,W --line-length 130 app dancecoach scripts tests` | All checks passed |
| Frontend build | `npm run build` | ✓ built, 0 errors, 0 warnings (main 300.3 kB / 94.9 kB gzip; Results 33.7 kB; Progress 16.8 kB) |

New tests (26):
- `tests/unit/test_phase3d.py` (21): no mistakes for each identical routine (3); `arm_under_extension` (elbows +45° bend), `elbow_drop` (arms −40°), `shallow_bend` + `knee_stiffness` (knee bend × 0.3), `torso_lean` (+25° lean), `hip_sway`, `timing_lag` (0.3 s delay, and *no* `tempo_rush`), `tempo_rush` (1.4× faster), `mirrored_orientation` + worst-first sorting, `off_beat_rhythm` count from beat/peak arrays; live scorer self = 100 (±0.5) and bounded, bent right elbow → worst joint + "too bent" cue, no-person/parse errors; badges empty/earned-from-history/streak progress/null metric; style classifier synthetic end to end (3×3 confusion matrix, sum = test windows, all 4 files), folder mode + no sequence leak, COCO-17 converter.
- `tests/integration/test_api_phase3d.py` (5): **`test_live_websocket_scoring`** (real FastAPI `TestClient` WebSocket: 12 reference landmark frames all score in [0, 100] and ≥ 99, a bent-elbow frame scores < 90 with an elbow cue, bad frame/non-JSON keep the socket open, ping/reset); bad routine / difficulty / token / `AUTH_MODE=on` rejection and token success; JPEG with a fake extractor → `LIVE_IMAGE_UNSUPPORTED`, invalid base64 → `VALIDATION_ERROR`; **real MediaPipe JPEG frame** (grey image → `person_detected: false`) **with no file added under `data/`**; badges endpoint (0 → `first_step` + `pro_challenger` after one Pro session, guest session does not leak) + `mistakes` in results.

**Measured live-mode timings (box CPU, single core path, not the Windows laptop):** landmark scoring 0.24 ms/frame; JPEG decode + MediaPipe lite on 320-px frames 22.3 ms/frame (60 frames from `real_8s.mp4`; person found in 40). So ~8 fps is comfortably within budget on the box; Windows numbers are **not measured yet**.

**Synthetic calibration observations (from a probe script, not a test):** mirrored `demo-step-touch` was tagged `tempo_rush` + `mirrored_orientation` — the routine is left/right alternating, so a mirror looks like a half-period time shift. Tags can co-occur for one root cause.

## How to test (Windows PowerShell)
```powershell
cd C:\Users\ASUS\dancecoach-ai\backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt                  # no new packages beyond 3C (sklearn/joblib were already there)
python -m pytest -q                                   # expect 212 passed (real-clip/model tests skip if media/model absent)
python -m pytest -q tests\unit\test_phase3d.py tests\integration\test_api_phase3d.py
ruff check --select E,F,W --line-length 130 app dancecoach scripts tests
python scripts\train_style_classifier.py --synthetic 6 --out-dir ..\data\style_model_demo   # SYNTHETIC smoke run
Get-Content ..\data\style_model_demo\report.txt
uvicorn app.main:create_app --factory --port 8000
```
```powershell
cd C:\Users\ASUS\dancecoach-ai\frontend
npm ci; npm run build; npm run dev                    # http://localhost:5173
```
Manual checklist (Chrome/Edge on Windows): (1) Analyse a clip → Results → Coaching panel shows mistake pills; hover shows tip + evidence %. (2) Click **🔊 Read aloud** → summary + 3 tips spoken; **■ Stop** stops; turn Wi-Fi off and it still works if Windows has a local voice. (3) Progress → Badges grid: First Step earned after one session; analyse with difficulty Pro → Pro Challenger. (4) Analyse → **🎯 Live Coach** → Start → allow camera → gauge and cue update; deny camera → friendly message; stop backend → "Cannot reach the local backend". (5) During Live Coach, `data\` gains no new files. (6) Optional real training: put pose JSONs in `D:\poses\<style>\*.json` and run `python scripts\train_style_classifier.py --data-dir D:\poses --model rf`.

## Self-review / Known issues (carry into Documentation)
1. **Mistake thresholds are PLACEHOLDER** (calibrated on synthetic motion only). Tags can co-occur for one cause (e.g. mirroring a symmetric routine also triggers `tempo_rush`/`timing_lag`; a lean also shifts shoulder angles → `elbow_drop` minor). Confidence is rule-evidence strength, not a probability. No human-labelled validation.
2. **Live mode matching is a ±0.75 s windowed nearest-pose search**, not DTW; it assumes the learner starts with the reference and the routine loops. It can "lock on" to a similar pose from a different count in repetitive routines. No music sync in live mode.
3. Live mode is **build-checked only** in the browser (no browser on the box): webcam capture, WebSocket through the Vite proxy, and speech were not clicked through. **VERIFY** on Windows Chrome/Edge.
4. Live JPEG frames are processed in the backend process; the frame bytes exist briefly in RAM (Python `del` does not zero memory). Nothing is written to disk (tested). Single extractor per connection; many simultaneous live clients would compete for CPU.
5. WebSocket token goes in the query string (browsers can't set WS headers) → it may appear in uvicorn access logs. Acceptable locally; for deployment use a short-lived WS ticket.
6. Voice uses whatever voices the OS/browser provides; some browsers use online voices for certain languages — we prefer `localService` voices but cannot guarantee one exists. Speech text strips en/em dashes only.
7. Style classifier: **no real-data training run, no real accuracy number.** AIST++ loader + COCO-17 mapping + genre codes are **VERIFY** (written from the docs, not tested on the real pickles; loading pickles executes code — only use official files). Hand-made features + logreg/RF/MLP; ST-GCN/LSTM from the master prompt is future work. Synthetic 1.0 accuracy is expected (three very different generated motions) and meaningless for real dance styles.
8. Badges have no "newly earned" notification and no persistence of earn time beyond the session timestamp; thresholds are product choices (PLACEHOLDER).
9. Mistakes are not yet included in the PDF report or the optional LLM payload (deliberately — LLM allow-list unchanged).
10. Process note: the box was replaced mid-phase (~17:51 IST) and several just-written files were lost; they were re-created and the full suite re-run afterwards (numbers above are from the final run).
