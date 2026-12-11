# DanceCoach AI: Phase 3C — Feedback engine, JWT auth, progress, vector PDF, admin library, full website, Docker & CI

**Date:** 11 Dec 2026 (IST) · **Scoring version:** `v2-3b` (unchanged; 3C adds no new scoring) · **Feedback version:** `fb-1`

> **Number honesty.** Every test count below came from commands run on the box on 11 Dec 2026. No accuracy claim is made for the coaching cues: they restate measured angle/lag numbers, and thresholds are still **PLACEHOLDER** (synthetic calibration only, not validated against human ratings). The Claude rewrite was tested **only against a mocked HTTP transport** — no real Anthropic API call was made (no key on the box).

## Goal
Turn the 3B numbers into coaching (ranked, merged, timestamped cues + strengths + summary + drills), offline by default with an optional numbers-only Claude rewrite; add JWT auth with roles and guest mode; progress tracking with streaks; a privacy-preserving vector PDF; admin routine upload/delete; complete all six website pages; and package with Docker Compose + GitHub Actions.

## Assumptions (defaults chosen)
| # | Assumption | Why |
|---|---|---|
| C1 | `AUTH_MODE` = `off` / `optional` (**new default**) / `on` (`jwt` = alias of `on`). `optional`: no token → shared demo guest; a token (must be valid, else 401) → that user; admin routes need an admin token. | Guest/demo works with zero setup; real users get personal history. |
| C2 | JWT HS256 (PyJWT); `JWT_SECRET` empty → random 64-byte secret generated once in `data/db/.jwt_secret` (gitignored `data/`). | No hard-coded secret anywhere. |
| C3 | Admins only via `scripts/create_admin.py` or `DEMO_ADMIN_EMAIL` + `DEMO_ADMIN_PASSWORD` (both must be set); register always creates `learner`. | Matches Phase 2 rule; no default admin password. |
| C4 | `<video src>` cannot send headers, so results return **signed media URLs** (`?st=`, 15-min token bound to one session). Same for `pdf_url`. | Design 5.7 N5. |
| C5 | Claude call = Anthropic Messages API over `httpx` with **forced tool use** (`tool_choice`) for structured JSON; default model `claude-haiku-5-5` (configurable `LLM_MODEL`, model list checked on docs.anthropic.com 11 Dec 2026). No SDK dependency. | Tool use is the long-stable structured-output path; httpx lets tests inject `MockTransport`. |
| C6 | Admin upload is **synchronous** (returns `201` with a ready routine) instead of Phase 2's `202` + async ingest. | One admin action at a time; simpler and fully testable. Deviation noted. |
| C7 | Reference `pose.json` keeps the **raw** pose; upload runs `preprocess()` only as a usability check (the pipeline preprocesses both sides at compare time — storing preprocessed data would double-normalise). | Consistency with 3A/3B. |
| C8 | Additive migration: `reference_routines.description` (≤ 1000 chars) — applied automatically to existing DBs. | Brief asked for a description field. |
| C9 | Routines used by sessions are **deactivated** (hidden) on DELETE; unused ones are hard-deleted with their files. | FK `ON DELETE RESTRICT` protects history. |
| C10 | Streaks use calendar days in the user's timezone; the current streak stays alive until the end of the day after the last practice. | Common streak convention. |

## Plan (as executed)
1. Deps + pins. 2. `feedback.py` (+ `timeline.problem_candidates`) wired into `compare_poses`. 3. Security, deps, auth router. 4. Progress service/router. 5. Routines admin. 6. Worker persistence + optional LLM + `coaching.json`. 7. `report_pdf.py` + endpoint + signed media. 8. Tests. 9. Frontend. 10. Docker/CI. 11. Docs.

## What was built
**Pipeline (`backend/dancecoach/`)**
- `feedback.py` — offline engine: candidates → `merge_windows` (overlap or gap ≤ 0.5 s, primary = highest importance, secondary joints listed) → rank → cues such as *"Left elbow was 25° more bent than the reference at 0:12 — extend the arm a little more through 0:11–0:13."* / *"Left arm was 25° lower than the reference at 0:12 — lift it slightly higher from the shoulder through 0:11–0:13."*; timing cues (*"You were 0.6 s behind…"*); strengths (joints with mean dev ≤ 0.6 × yellow band and ≤ 5 % red frames; metrics ≥ 80); summary; drills (7-drill library). LLM: `LlmPayload` Pydantic allow-list (`extra="forbid"`), `build_request_body`, `parse_reply`, per-item number check (every number in a rewrite must match a number in the text it replaces, ±0.5), one retry on 429/5xx, fallback on any error.
- `timeline.py` — `problem_candidates()` split out (3B `problem_moments()` unchanged in behaviour).
- `pipeline.py` — `Comparison.coaching`; timeline = merged/ranked issues (same keys as 3B + `joints`, `deviation`, `unit`); `analysis.json` gains `coaching` and `snapshots` (2D landmark numbers of learner vs aligned reference at the top-3 issue peaks, for the PDF).
- `report_pdf.py` — ReportLab platypus + `reportlab.graphics` only: dark navy header with pink rule, overall + 5 metric bars (weights), radar chart, per-joint bar chart (mean bar + max tick), stick-figure comparisons (pink learner with severity-coloured joints vs teal reference), coaching summary + source, ranked issues table, strengths, drills, warnings, disclaimer, privacy footer on every page (deleted-at time or "retained at your request").

**App (`backend/app/`)**
- `core/security.py` (Argon2id via argon2-cffi `PasswordHasher`, JWT access + media tokens), `core/config.py` (auth, LLM, admin seed, reference retention settings), `core/errors.py` (+`UNAUTHENTICATED`, `INVALID_CREDENTIALS`, `FORBIDDEN`, `GUEST_MODE_DISABLED`, `EMAIL_TAKEN`, `SESSION_BUSY`, warning `LLM_FALLBACK_USED`).
- `api/v1/deps.py` (`current_user`, `authenticated_user`, `require_admin`), `api/v1/auth.py` (register, login, guest, GET/PATCH/DELETE me), `api/v1/progress.py` + `services/progress_service.py`, `api/v1/routines.py` (POST/DELETE admin, GET preview), `api/v1/analysis.py` (`coaching` block, `pdf_url`, `GET /analysis/{id}/report.pdf` + `/sessions/{id}/report.pdf`, `?st=` media auth), `workers/analysis_worker.py` (optional LLM in stage `feedback`, summary/issue/strength rows, `coaching.json`), `db/base.py` migration, `services/seed_service.ensure_admin`, `scripts/create_admin.py`.
- Note: routers live in `app/api/v1/` (the existing 3A layout), not `app/routers/`.

**Frontend (`frontend/src/`)** — `api/client.js` (token, auth header, PDF blob download), `auth/AuthContext.jsx`, responsive navbar with hamburger + guest/user indicator; pages: **Landing** (hero, privacy badge, 3-step how-it-works, CTAs), **Analyse** (routine preselect via `?routine=`, Upload / **Webcam** tabs with `MediaRecorder` and graceful "no camera / not supported" messages, music, difficulty, retention toggle defaulting from profile), **Results** (+ `CoachingPanel` with offline/Claude badge, clickable cues that loop the moment, drills; **Download PDF report**), **Progress** (5 stat cards incl. streaks, Recharts line chart of overall + 5 metrics, history table → Results), **Library** (style/difficulty filters, cards with BPM/duration, "Practice this routine", admin upload modal + remove), **Auth/Profile** (`/auth`, `/profile`: sign in, register, guest, role, defaults, sign out).

**Packaging** — `backend/Dockerfile` (python:3.12-slim + ffmpeg/libgl, non-root, healthcheck), `frontend/Dockerfile` (node:22 build → nginx:1.27 with `/api` proxy + SPA fallback), `docker-compose.yml` (data/models volumes, optional `.env`), `.github/workflows/ci.yml` (ruff, pytest, `npm ci && npm run build`).

**New pinned deps:** `PyJWT==2.15.1`, `argon2-cffi==25.1.0`, `argon2-cffi-bindings==26.2.0`, `reportlab==5.1.3`, `httpx==0.29.0` (moved to runtime); dev: `pypdf==7.3.1`, `PyYAML==6.0.4`.

## Test results (box, 11 Dec 2026)
| Check | Command | Result |
|---|---|---|
| Full suite | `python -m pytest -q` | **186 passed, 0 failed, 0 skipped** (49 s; 157 existing + 29 new); 1 harmless Starlette/httpx deprecation warning |
| Lint | `ruff check --select E,F,W --line-length 130 app dancecoach scripts tests` | All checks passed |
| Frontend build | `npm run build` | ✓ built, 0 errors, 0 warnings (main 294.7 kB / 93.2 kB gzip; Results 32.8 kB; Progress 15.6 kB; shared Recharts chunk 380.9 kB) |
| Compose / CI YAML | `yaml.safe_load` on both files | both parse; `docker` not installed on the box, so `docker compose config/build` is **not verified** |

New test files (29 tests): `tests/unit/test_feedback.py` (12: exact cue style, window merging, ranking/strengths/summary/drills, offline pipeline cue, **`test_llm_payload_contains_only_numeric_metric_fields`**, extra-field rejection, rewrite + number check, 4 failure fallbacks, network error / disabled / not-configured), `tests/unit/test_report_pdf.py` (2, incl. **`test_pdf_has_zero_raster_images`**: pypdf walks every page's `/XObject` resources, checks content streams for inline `BI` images, and scans raw + decompressed streams for `/Subtype /Image` → none), `tests/unit/test_progress_security.py` (9: streak cases, timezone day boundary, Argon2id, JWT expiry/type/binding), `tests/integration/test_api_phase3c.py` (6: register/login/me/patch/guest + 401s, `AUTH_MODE=on`, admin guard 401/403 + upload/slug/raw-video deletion/deactivate/delete, progress + coaching + signed media + PDF endpoint, PDF 409 before done, worker LLM fallback with mocked 503 + `LLM_FALLBACK_USED`). One existing assertion changed intentionally: `/meta` `auth_mode` default is now `optional`.

**Privacy test detail:** the outbound request captured by `httpx.MockTransport` must have exactly `{model, max_tokens, system, messages, tools, tool_choice}`, a single `text` content block (no image/document blocks), a payload with exactly the 10 allow-listed top-level keys, no key containing video/frame/image/path/file/email/user/name/session/landmark/pixel/url/id, only number/short-string/null leaves, and no value that looks like a path, filename, email, data-URI or base64 blob.

## How to test (Windows PowerShell)
```powershell
cd C:\Users\ASUS\dancecoach-ai\backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m pytest -q                                   # expect 186 passed (real-clip tests skip if media absent)
python -m pytest -q tests\unit\test_report_pdf.py tests\unit\test_feedback.py
ruff check --select E,F,W --line-length 130 app dancecoach scripts tests
$env:DANCECOACH_ADMIN_PASSWORD = "choose-a-long-password"; python scripts\create_admin.py --email you@example.com --name "Shreesh"; Remove-Item Env:DANCECOACH_ADMIN_PASSWORD
uvicorn app.main:create_app --factory --port 8000
```
```powershell
cd C:\Users\ASUS\dancecoach-ai\frontend
npm ci; npm run build; npm run dev                    # http://localhost:5173
```
Optional AI rewrite (only numbers leave the PC): in `.env` set `ENABLE_LLM_FEEDBACK=true` and `ANTHROPIC_API_KEY=...`, restart; the Coaching panel badge switches to "Claude AI rewrite".
Docker (if Docker Desktop is installed): `docker compose up --build` → http://localhost:8080.

Manual checklist: (1) Guest: analyse a clip → Coaching panel shows "Offline rule-based coaching", cues have degrees + times, clicking a cue loops it. (2) Download PDF → open it: vector charts, stick figures, privacy footer. (3) Register → analyse twice → Progress shows streak 1, chart, history links. (4) Sign in as admin → Library → Upload routine → it appears; Practice this routine preselects it; remove it (used → hidden). (5) Learner account cannot see the upload button; `curl.exe -X DELETE http://127.0.0.1:8000/api/v1/routines/1` → 401. (6) Webcam tab: deny camera → friendly message. (7) `data\tmp_uploads\` empty after each analysis/upload.

## Self-review / Known issues (carry into 3D & Documentation)
1. **Real Claude call not exercised** (no key on the box); request shape follows the Messages API tool-use format — **VERIFY** once with a real key. Default model id `claude-haiku-5-5` is configurable.
2. **Webcam WebM from MediaRecorder** often lacks duration metadata; `probe()` may report an odd duration / `VIDEO_UNREADABLE` on some browsers — **VERIFY** in Chrome/Edge on Windows; fallback is uploading a file. UI is build-checked only, not clicked through in a real browser (no browser on the box).
3. Admin upload is synchronous; a 5-minute reference on CPU can take ~2 min and the HTTP request waits (nginx timeout set to 300 s).
4. Shared demo guest: in `optional` mode all anonymous users on one machine share one history (by design for a local app); "private guest" (`/auth/guest`) creates its own account. Guest purge after N days (Phase 2 A3) not implemented.
5. Number check on LLM text is a heuristic (±0.5 tolerance) — it blocks invented numbers but cannot catch a wrong joint name; rewrite is labelled clearly.
6. Cue wording maps joint-angle sign to body language ("more bent", "lower"); shoulder "lower/higher" means the hip–shoulder–elbow angle, which is an approximation for arms crossing the body. Thresholds remain PLACEHOLDER.
7. No rate limiting on `/auth/login` (`RATE_LIMITED` from Phase 2 not built); JWTs are not revocable before expiry (120 min default). Token stored in `localStorage` (XSS risk acceptable for a local app; documented).
8. `docker compose` / image builds not run (no Docker on the box); CI workflow not yet run on GitHub (nothing pushed). PyYAML parses the `on:` key as `true` (YAML 1.1) — GitHub Actions handles it correctly.
9. `DELETE /progress/history`, `PATCH /admin/routines` and `GET /analysis` (N9 list) from Phase 2 were not built; Progress returns history instead.
10. PDF is generated on each request (≈0.1–0.3 s for a short session); not cached.

Per Shreesh's instruction the team proceeds automatically to Phase 3D (stretch) and Documentation.
