# DanceCoach AI: Mini Project Report Outline

**Project:** DanceCoach AI (AI-Based Dance Instructor) · **Student:** Shreesh Kallapur · **Department:** Information Science and Engineering
**Prepared:** 11 Dec 2026 (IST) · **Sources:** `docs/phase1-analysis.md`, `docs/phase2-design.md`, `docs/phase3a-mvp-report.md` … `docs/phase3d-report.md`, `README.md`

> **Number honesty.** Every measured number below comes from a command run on the **build box** (CPU: Intel Xeon,
> 8 logical cores, Linux, no GPU; Python 3.12.16; MediaPipe PoseLandmarker **lite**) on 11 Dec 2026, or is quoted
> from a cited paper as that paper's own claim. Numbers for the Windows ASUS laptop, screenshots, the human-rating
> correlation study and all scoring thresholds are **`PLACEHOLDER`**. Unverified external details keep their **`VERIFY`** tag.
> Fill in college name, guide name, USN and academic year where marked `PLACEHOLDER`.

Suggested front matter (college format): Title page → Certificate → Declaration → Acknowledgement → Abstract → Table of contents → List of figures → List of tables → Chapters 1–8 → References → Appendices.

---

## Title Page
- **Title:** DanceCoach AI: An AI-Based Dance Instructor using Pose Estimation and Dynamic Time Warping
- Submitted in partial fulfilment of the requirements for the degree of Bachelor of Engineering in Information Science and Engineering
- By: Shreesh Kallapur (USN: `PLACEHOLDER`), team members if any: `PLACEHOLDER`
- Under the guidance of: `PLACEHOLDER` · Department of Information Science and Engineering · `PLACEHOLDER` (college) · Academic year `PLACEHOLDER`

## Abstract (draft, ~200 words)
Learners who practise dance alone rarely get structured feedback on what they did differently from a professional:
which joint, at which moment, by how much, and whether they were early or late. DanceCoach AI is a privacy-first,
reference-based dance coach that runs on a normal laptop. A learner uploads a dance video and chooses a reference
routine and difficulty. The system extracts 33 body landmarks per frame with MediaPipe Pose Landmarker, normalises
the pose (hip-centred, torso-scaled), aligns learner and reference with exact Dynamic Time Warping inside a
Sakoe–Chiba band, and computes five interpretable scores from 0 to 100 (Posture, Synchronization, Body movement,
Rhythm, Balance) combined into a weighted Overall score (default weights 25/20/20/15/20). Ranked, time-stamped
coaching cues, side-by-side and ghost-overlay skeleton videos, a problem-moments timeline, a body heatmap, progress
tracking and a vector-only PDF report are delivered through a React web app backed by FastAPI and SQLite. Videos are
processed locally and deleted after analysis unless the user opts in; the optional language-model rewrite receives
only numeric metrics. On the build box, 212 automated tests pass, identical clips score 100.0, time-stretched clips
score 91.9–94.8 after DTW, and a 60 s clip is analysed in about 34 s per minute of video on CPU. Scores have not yet
been validated against human judges.

---

## 1. Introduction

### 1.1 Background
- Dance learning traditionally relies on an instructor watching the learner; online videos give no feedback loop.
- Markerless pose estimation (OpenPose, BlazePose/MediaPipe, RTMPose, YOLO-Pose) now gives 2D body keypoints from ordinary video on consumer hardware.
- Sequence alignment (DTW) and audio beat tracking (librosa) make it possible to compare movement and timing.

### 1.2 Problem statement
Given a learner's recorded dance video and a professional reference routine, automatically and **privately** compute
interpretable similarity scores for posture, synchronization, body movement, rhythm and balance, and turn them into
specific, time-stamped, constructive feedback and visual comparison.

### 1.3 Objectives (from Phase 1 §3a)
| ID | Objective | Evidence so far (build box) |
|---|---|---|
| O1 | Extract 2D pose from learner and reference videos locally. | MediaPipe Tasks PoseLandmarker integrated; detection-rate target (≥ 90 % on clean clips) not separately tabulated → report per clip if needed (`PLACEHOLDER`). |
| O2 | Score five aspects + overall on 0–100 with documented formulas. | Formulas in README and `/api/v1/meta/scoring`; identical-vs-itself = 100.0; bounds tested with random inputs. |
| O3 | Handle tempo/length differences with DTW. | Time-stretched ×1.25 / ×0.8 score 91.9–94.8 after DTW; a direct "with DTW vs without DTW" comparison was not recorded (`PLACEHOLDER` if the report needs it). |
| O4 | Specific, time-stamped feedback naming joint, deviation and time. | Timeline injection test finds an injected error; cues name joint, degrees and time. |
| O5 | Privacy: local processing, deletion, numeric-only external calls. | Deletion tests (success and failure paths); PDF zero-image test; LLM payload allow-list test. |
| O6 | Run on a normal laptop CPU in practical time; usable web UI. | Box: 85.5–89.6 FPS extraction, 33.5–33.9 s per minute of video. Laptop: `PLACEHOLDER`. UI build-checked, browser click-through `PLACEHOLDER`. |

### 1.4 Scope
Upload/webcam input; routine, difficulty and optional music selection; local pose extraction; preprocessing; DTW;
five metrics + weighted overall; ranked feedback with optional numeric-only LLM rewrite; side-by-side and ghost-overlay
videos; results dashboard; JWT accounts and guest mode; progress, streaks and badges; vector PDF; reference library with
admin upload; mistake tags; voice read-aloud; live webcam coaching (stretch).

### 1.5 Out of scope
Multi-person/partner dance; training a dance-quality scoring model; hand/finger and facial detail; artistic quality or
style authenticity; mobile apps and cloud scale; medical or injury-prevention claims.

### 1.6 Organisation of the report
One paragraph describing Chapters 2–8.

---

## 2. Literature Review

### 2.1 Summary table (14 works verified in Phase 1 §3b, checked 11 Dec 2026)
| # | Work | Year | Contribution | Relevance | Limitation |
|---|---|---|---|---|---|
| L1 | OpenPose: Cao, Simon, Wei, Sheikh, CVPR 2017 | 2017 | Bottom-up multi-person 2D pose with Part Affinity Fields | Baseline skeleton comparison; multi-person | Heavier; academic/non-commercial licence; more setup on Windows |
| L2 | BlazePose/MediaPipe Pose: Bazarevsky et al., CVPR 2020 Workshop | 2020 | Lightweight 33-landmark single-person pose for on-device use | **Chosen** pose estimator; feet landmarks for balance | Single-person; viewpoint dependent; estimated depth |
| L3 | RTMPose: Jiang et al., arXiv:2303.07399 | 2023 | Top-down real-time pose (authors report 75.8 % AP, RTMPose-m, COCO) | Optional upgrade | Needs detector; MMPose stack harder on Windows; COCO-17 |
| L4 | YOLO-Pose (Ultralytics YOLOv8/YOLO11-pose) | 2023/2024 | Single-stage detection + 17 keypoints | Alternative; GPU-friendly | 17 keypoints; AGPL-3.0 |
| L5 | VideoPose3D: Pavllo et al., CVPR 2019 | 2019 | 2D→3D lifting with temporal convolutions | Optional 3D upgrade | Extra model and error source |
| L6 | MotionBERT: Zhu et al., ICCV 2023 | 2023 | Transformer motion representation incl. 3D lifting | Optional 3D upgrade | Heavier; PyTorch |
| L7 | Classical DTW: Berndt, Clifford, KDD-94 workshop | 1994 | DP alignment of time series | Core alignment | O(N·M); over-warping without constraints |
| L8 | FastDTW: Salvador, Chan, IDA 2007 | 2007 | Approximate linear-time DTW | Optional mode | Approximate; Wu & Keogh (TKDE 2022) argue constrained exact DTW is often faster |
| L9 | Soft-DTW: Cuturi, Blondel, ICML 2017 | 2017 | Differentiable DTW loss | Optional variant | Mainly for training models |
| L10 | AIST++: Li, Yang, Ross, Kanazawa, ICCV 2021 | 2021 | 1,408 dance sequences, 10 genres, with music | Reference motions / style classifier data | No quality labels; licence restricts redistribution (annotation licence `VERIFY`) |
| L11 | FineDance: Li et al., ICCV 2023 | 2023 | 14.6 h full-body mocap, 22 genres | Reference motions with hands | Non-commercial research only; no redistribution |
| L12 | AQA: Parmar, Morris, CVPR Workshops 2017 | 2017 | Scores action quality from video features | Motivates evaluation by correlation with human ratings | Needs labels; not explainable |
| L13 | Beat tracking: Ellis, JNMR 2007; librosa: McFee et al., SciPy 2015 | 2007/2015 | DP beat tracker implemented in librosa | Rhythm metric beat source | Constant-tempo assumption; octave errors |
| L14 | madmom: Böck et al., ACM MM 2016 | 2016 | RNN beat/downbeat tracking | Optional stronger tracker | Windows compatibility `VERIFY` |

### 2.2 Research gap
Existing pieces are mature but separate. A useful learner coach must be (1) explainable (joint, time, amount),
(2) multi-aspect, (3) robust to tempo and length differences, (4) private and runnable on a normal laptop, and
(5) honest about validity, since no public labelled dance-quality dataset is available.

### 2.3 Our approach
Transparent reference-based pipeline: MediaPipe → normalisation → banded DTW → five documented metrics → ranked
feedback → skeleton visualisation → deletion. The claimed novelty is **integration and explainability**, not a new
pose or alignment algorithm.

---

## 3. System Requirements and Feasibility

### 3.1 Functional requirements (FR1–FR37, Phase 1 §3e)
Include the full FR table from `docs/phase1-analysis.md` §3e. Short list:
FR1 upload · FR2 validation · FR3 choose routine · FR4 difficulty · FR5 optional music · FR6 33 landmarks locally ·
FR7 no-person detection · FR8 low-light warning · FR9 hip-centre/torso-scale · FR10 smoothing/gaps/resample ·
FR11 DTW · FR12 Posture · FR13 Synchronization · FR14 Body movement · FR15 Rhythm · FR16 Balance · FR17 weighted Overall ·
FR18 ranked feedback · FR19 optional LLM rewrite · FR20 offline templates · FR21 side-by-side video · FR22 ghost overlay ·
FR23 results dashboard · FR24 slow-motion loop · FR25 background jobs · FR26 delete upload unless opted in ·
FR27 clear failure messages · FR28 JWT auth · FR29 progress · FR30 PDF · FR31 reference library + admin upload ·
FR32 library-from-folder script · FR33 delete stored data · FR34 formulas in UI · FR35 live webcam (stretch) ·
FR36 style classifier (stretch) · FR37 badges/streaks/voice (stretch).

**Implementation status notes (honest):**
- FR22: the ghost overlay is drawn on a dark skeleton canvas (privacy by design), not on the learner's real video frames; `ghost_on_video` was not built.
- FR33: `DELETE /api/v1/auth/me` deletes the account and all its sessions and files; per-session delete and delete-all-history endpoints were not built → **partly implemented**.
- FR36: training/evaluation script built (scikit-learn on 52 window features instead of ST-GCN/LSTM); **no real-data training run**.

### 3.2 Non-functional requirements (NFR1–NFR16)
NFR1 local processing · NFR2 deletion incl. failure · NFR3 CPU performance reporting · NFR4 usability/states ·
NFR5 accessibility · NFR6 responsiveness · NFR7 Windows portability · NFR8 reproducibility · NFR9 maintainability ·
NFR10 testability · NFR11 security · NFR12 robustness · NFR13 explainability · NFR14 LLM failure tolerance ·
NFR15 licence compliance · NFR16 store derived data, not raw video. (Full criteria: Phase 1 §3e.)

### 3.3 Feasibility
- **Technical:** MediaPipe runs on CPU; DTW on 15 FPS sequences is cheap (0.02–0.18 s measured); stack is pip/npm installable on Windows. Laptop results `PLACEHOLDER`.
- **Economic:** all core libraries open source; SQLite needs no server; optional Claude usage costs money (pricing `VERIFY`).
- **Operational:** single-user local demo; Docker Compose optional; filming guidance in UI.
- **Schedule:** relative effort plan in Phase 1 §3d (deadline `PLACEHOLDER`).

### 3.4 Ethical, privacy and licence analysis
- Videos can identify people → local processing, deletion unless opted in, skeleton-only outputs, vector-only PDF.
- Consent notice for people appearing in videos; minors only with guardian involvement.
- External API: numeric metrics and short derived text only; key only in `.env`; provider retention terms `VERIFY`.
- AIST++ / AIST Dance DB and FineDance licence restrictions (see README); no dataset files in the repository.
- Fairness: pose models may differ across body types, clothing and skin tones; stated as a limitation.

### 3.5 Risks and mitigations
Summarise R1–R16 (camera angle, occlusion, lighting, body proportions, subjectivity, clip lengths, music mismatch,
mirroring, multiple people, DTW over-warping, FastDTW approximation, privacy leak, resource limits, Windows installs,
licences, calibration). Table in Phase 1 §3f.

---

## 4. System Design

### 4.1 Diagrams (rendered files in `docs/diagrams/`)
| Fig. | Diagram | File |
|---|---|---|
| 4.1 | System architecture | `docs/diagrams/01-architecture.svg` |
| 4.2 | Use case (Learner, Admin, external LLM API) | `docs/diagrams/02-use-case.svg` |
| 4.3 | DFD level 0 (context) | `docs/diagrams/03a-dfd-level0.svg` |
| 4.4 | DFD level 1 | `docs/diagrams/03b-dfd-level1.svg` |
| 4.5 | Sequence: one analysis session | `docs/diagrams/04-sequence.svg` |
| 4.6 | Class diagram: pipeline | `docs/diagrams/05a-class-pipeline.svg` |
| 4.7 | Class diagram: web/service layers | `docs/diagrams/05b-class-web.svg` |
| 4.8 | Class diagram: SQLAlchemy models | `docs/diagrams/05c-class-models.svg` |
| 4.9 | ER diagram | `docs/diagrams/06-er.svg` |
| 4.10 | Job lifecycle state machine | `docs/diagrams/07-job-state.svg` |
| 4.11 | UI screen map | `docs/diagrams/08-screen-map.svg` |

Note: use-case and DFD diagrams use flowchart notation because Mermaid has no native types for them.

### 4.2 Database design
Seven tables in 3NF (`docs/diagrams/phase2_schema.sql`, verified against SQLite 3.46.1 in Phase 2):
`users`, `reference_routines`, `analysis_sessions`, `metric_scores`, `feedback`, `joint_stats`, `session_warnings`.
Phase 3C added one column, `reference_routines.description` (additive migration). Delete rules: user → sessions cascade;
routine used by sessions → deactivated (FK RESTRICT). Badges are computed on read (no badge table).

### 4.3 API design
Phase 2 specified 28 core REST endpoints + 2 reserved for 3D, with 30 error codes in a uniform error envelope.
Implemented routes (from the code): `/auth/register|login|guest|me`, `/meta`, `/meta/scoring`, `/routines`,
`/routines/{id}`, `/routines/{id}/preview`, `POST`/`DELETE /routines/{id}` (admin), `/analysis`, `/analysis/{id}/status|results|data|media/{kind}|report.pdf`,
`/progress`, `/progress/summary`, `/progress/badges`, `/health`, `/health/ready`, `WS /live`, plus `/sessions…` aliases.
Media and PDF URLs are signed (`?st=`, 15 min). Deviations from the design: admin routine paths are `/routines` not
`/admin/routines`; admin upload is synchronous (201); progress is returned by `GET /progress`.

### 4.4 UI design
Six pages: Landing, Analyse (upload / webcam / Live Coach tabs), Results, Progress, Library, Login/Profile.
Dark navy/purple theme with pink and teal accents; wireframes in Phase 2 §6. Screenshots: `PLACEHOLDER`.

### 4.5 Traceability
Phase 2 matrix maps **37/37 FRs** to phase, module(s), endpoint(s), UI screen and test IDs, with **0 orphan FRs**
(Phase 2 §7.3). Include the matrix as an appendix.

---

## 5. Implementation

### 5.1 Technology stack
Python 3.12, MediaPipe 1.3.0 (Tasks API), OpenCV, NumPy, SciPy, librosa, numba, fastdtw, FastAPI, SQLAlchemy, SQLite,
PyJWT, argon2-cffi, ReportLab, scikit-learn; React 19, Vite 8, Tailwind CSS 4, Recharts 2; Docker Compose; GitHub Actions.
(Pinned versions in `backend/requirements.txt` and `frontend/package.json`.)

### 5.2 Pose extraction (3A)
MediaPipe Tasks `PoseLandmarker` in VIDEO mode, 33 landmarks × (x, y, z, visibility); frames decoded with OpenCV,
capped at 30 FPS before extraction; reference poses precomputed in the library.

### 5.3 Validation (3A)
Magic-byte container sniffing, size/duration limits, median luma and person check on 30 sampled frames; decision table
for LOW_LIGHT / NO_PERSON_DETECTED.

### 5.4 Preprocessing (3A)
Aspect correction → visibility threshold 0.5 → linear interpolation of gaps ≤ 0.5 s → hip-midpoint centring →
sequence-median torso scaling → Savitzky–Golay smoothing (window 9, order 2) → resample to 15 FPS.

### 5.5 DTW alignment (3B)
Features: 12 key landmarks × (x, y); cost = RMS landmark distance in torso units; exact DTW in a slanted Sakoe–Chiba
band, radius = max(15 % of longer clip, 1 s), numba-compiled; outputs warping path, normalised distance, local lag,
tempo ratio. Local lag is measured against the tempo-normalised diagonal so uniform tempo changes are not double-punished.
Mirror check by a second DTW on the left-right mirrored learner.

### 5.6 The five metrics (3B)
Use the formulas from README "How scores are computed" (Posture, Synchronization, Body movement, Rhythm, Balance, Overall;
weights 25/20/20/15/20; difficulty bands). All thresholds `PLACEHOLDER`.

### 5.7 Visualisation (3A/3B)
Side-by-side skeleton video (learner left, reference right) and ghost overlay (pink learner with severity-coloured and
shape-coded joints, translucent teal reference); H.264 via ffmpeg / `imageio-ffmpeg`.

### 5.8 Feedback engine (3C)
Problem windows merged (overlap or gap ≤ 0.5 s) and ranked; template cues with joint, degrees and time; strengths,
summary, 7-drill library. Optional Claude rewrite using forced tool use for structured JSON, Pydantic allow-list
(`extra="forbid"`), number check (±0.5) on rewritten text, fallback to templates on any error.

### 5.9 Accounts, progress, PDF, library (3C)
Argon2id hashing; JWT HS256 (120 min default); `AUTH_MODE` off/optional/on; streaks by local calendar days; ReportLab
vector PDF; admin upload extracts pose and deletes the raw reference video by default; routines used by sessions are
deactivated instead of deleted.

### 5.10 Stretch features (3D)
- **Mistake classifier:** 10 deterministic rule tags with evidence numbers (rule-based, explainable).
- **Badges:** 8 badges computed from finished sessions.
- **Voice coaching:** browser `speechSynthesis`, local.
- **Live Coach:** browser sends 320-px JPEG frames (≤ 8 fps, one in flight) over `WS /api/v1/live`; decoded in memory,
  MediaPipe IMAGE mode, scored against the closest reference pose within ±0.75 s of the expected time; nothing written to disk.
- **Style classifier script:** 52 hand-made window features, logistic regression / random forest / MLP, split **by sequence**;
  outputs metrics, confusion matrix and model. Only a synthetic smoke test was run.

### 5.11 Packaging
`docker-compose.yml` (backend + nginx frontend on port 8080) and `.github/workflows/ci.yml` (ruff, pytest, npm build);
neither has been executed yet.

---

## 6. Testing and Evaluation

### 6.1 Test suite growth (build box)
| Phase | `python -m pytest -q` | Lint | Frontend |
|---|---|---|---|
| 3A | 103 passed | ruff clean | `npm run build` ok |
| 3B | 157 passed | ruff clean | ok |
| 3C | 186 passed | ruff clean | ok |
| 3D | **212 passed, 0 failed, 0 skipped** | ruff clean | ok |
| Documentation re-run | **212 passed** (72.6 s) | ruff clean | ok |

### 6.2 Sanity tests (3B scoring, intermediate; synthetic routines unless stated)
| Case | Overall | Notes |
|---|---|---|
| Identical vs itself (3 routines) | 100.0, 100.0, 100.0 | all five metrics 100 |
| + landmark jitter σ = 0.003 | 99.4 | |
| Time-stretched ×1.25 faster | 94.84 / 93.42 / 92.00 | rhythm 46.8–67.9 vs un-stretched BPM grid; `TEMPO_MISMATCH` |
| Time-stretched ×0.8 slower | 94.14 / 91.91 / 92.77 | same pattern |
| ×1.25 with sped-up music | 99.65 / 97.81 / 99.97 | |
| Mirrored | 82.02 (arm waves), 88.72 (step touch), 65.10 (squat reach) | all `MIRRORED_SUSPECTED` |
| Different moves (6 pairs) | 47.87 – 60.24 | |
| Real clip (real_8s.mp4) | self 100.0, mirrored 54.94, vs synthetic squat demo 31.04 | |

### 6.3 Robustness tests (simulated on synthetic landmarks; reference = step touch)
| Test | Perturbation | Overall |
|---|---|---|
| ROB-01 low light | jitter σ = 0.006 + random visibility 0.35–0.95 | 98.67 |
| ROB-02 occlusion | right arm missing in 15 % / 30 % of frames | 99.14 / 97.98 |
| ROB-03 camera distance | scale ×0.5 / ×1.6 + off-centre | 99.97 / 100.0 |
| ROB-04 body proportions | limbs ×1.2; limbs ×0.85 + torso ×1.1; torso ×0.8 | 96.55 / 96.16 / 94.30 |

### 6.4 Performance (build box CPU: Intel Xeon, 8 logical cores, Linux, lite model)
| Video | Pose FPS | Seconds per minute of video |
|---|---|---|
| oroko.webm, 60.06 s, with audio | 89.6 | 33.9 |
| oroko.mp4, 60.06 s, no audio | 85.5 | 33.5 |
| Live mode, 320-px JPEG frames | 22.3 ms/frame (0.24 ms per landmark frame) | — |
| **Windows ASUS laptop** | **`PLACEHOLDER`** | **`PLACEHOLDER`** |

### 6.5 Privacy verification
- Upload deleted after analysis unless opted in, and on failure (API tests).
- `test_pdf_has_zero_raster_images`: pypdf inspection finds no image XObjects, inline images or `/Subtype /Image`.
- `test_llm_payload_contains_only_numeric_metric_fields`: mocked outbound request has only allow-listed numeric/short-text fields.
- Live mode: real JPEG frame processed with no file added under `data/`.

### 6.6 Windows laptop benchmark — `PLACEHOLDER`
Run on the ASUS laptop and paste the output:
```powershell
cd C:\Users\ASUS\dancecoach-ai\backend
.\.venv\Scripts\Activate.ps1
python scripts\benchmark.py --video tests\benchmark_media\oroko.webm --runs 2
python scripts\benchmark.py --runs 3
```

### 6.7 Human-rating correlation study — `PLACEHOLDER` (not carried out)
Protocol (Phase 1 §3g): 10–20 consented learner clips; 5–10 anonymous raters score each clip 1–10 per aspect and overall;
aggregate by mean/median; inter-rater agreement (Krippendorff's alpha or ICC); Spearman and Pearson correlation with system
scores plus bootstrap confidence intervals. Until then the report must state: **"Scores have not been validated against human judgement."**

### 6.8 Style classifier — no real result
Synthetic smoke run (`--synthetic 6`): 3×3 confusion matrix, accuracy 1.00 on 18 test windows of three very different
generated motions. This only proves the script runs; it is **not** an accuracy result.

---

## 7. Limitations and Threats to Validity
1. **No human validation**; all thresholds `PLACEHOLDER`, tuned on 3 synthetic demo routines.
2. **Demo references are synthetic** stick figures, not professional dancers.
3. **Different moves score ~48–60**, not near zero (lenient bands; many joints agree).
4. **Mirrored symmetric moves** score 82–89 because the mirror equals a half-cycle time shift; the warning fires but the score is not low.
5. **2D viewpoint dependence**; the `BODY_ROTATED` warning is designed in the schema but not implemented.
6. **Body proportions affect Synchronization** (78.8–84.2 in ROB-04) because DTW cost uses torso-scaled coordinates.
7. **Rhythm:** BPM-grid fallback checks a steady pulse, not alignment to the real song; beat tracking on real dance music not evaluated; velocity peaks are a crude accent detector.
8. **Robustness tests are simulated** on landmarks, not real recordings under real lighting/occlusion.
9. **Performance numbers are from the build box**, not the laptop.
10. **UI, webcam, Live Coach and voice** are build-checked only, not clicked through in a browser on the box; MediaRecorder WebM duration metadata `VERIFY` on Windows.
11. **LLM:** the real Claude API call was not exercised (mocked only; `VERIFY` with a real key); the number check cannot catch a wrong joint name.
12. **Live mode** uses windowed nearest-pose matching, not DTW; can lock onto a similar pose at a different count; no music sync.
13. **Mistake tags** can co-occur for one cause; confidence is evidence strength, not probability.
14. **Style classifier** untrained on real data; AIST++ pickle format `VERIFY`.
15. **Security/ops:** no login rate limiting; JWTs not revocable before expiry; token in `localStorage`; single worker thread in the API process; shared demo guest history in `optional` mode.
16. **Not built:** per-session delete / delete-all history (FR33 partial), `PATCH /admin/routines`, `GET /analysis` list, `ghost_on_video`.
17. **Docker and CI** not executed; Windows wheels for MediaPipe/numba/librosa and SQLite JSON1 on Windows `VERIFY`.

---

## 8. Conclusion and Future Work

### 8.1 Conclusion
DanceCoach AI delivers an end-to-end, explainable and privacy-first dance feedback system: local pose extraction, DTW
alignment, five documented metrics, ranked coaching, visual comparison, progress tracking and PDF reports, backed by 212
passing tests and measured CPU performance on the build box. It measures similarity to a reference and is not yet
validated against human judgement.

### 8.2 Future work
- 3D pose: MediaPipe world landmarks or 2D-to-3D lifting (VideoPose3D, MotionBERT) to reduce viewpoint dependence.
- Angle- or limb-direction-based DTW features to reduce body-proportion effects; stronger mirror penalty.
- Learned style/mistake models (ST-GCN or LSTM) trained on AIST++ within its licence, with a real confusion matrix.
- Human-rating study and threshold calibration.
- Mobile/edge deployment (on-device pose in the browser), process-isolated workers, per-session data deletion.

---

## 9. References
1. Z. Cao, T. Simon, S.-E. Wei, Y. Sheikh, "Realtime Multi-Person 2D Pose Estimation Using Part Affinity Fields," *CVPR 2017*, pp. 7291–7299.
2. V. Bazarevsky, I. Grishchenko, K. Raveendran, T. Zhu, F. Zhang, M. Grundmann, "BlazePose: On-device Real-time Body Pose tracking," *CVPR 2020 Workshop on Computer Vision for Augmented and Virtual Reality*, arXiv:2006.10204.
3. T. Jiang, P. Lu, L. Zhang, N. Ma, R. Han, C. Lyu, Y. Li, K. Chen, "RTMPose: Real-Time Multi-Person Pose Estimation based on MMPose," arXiv:2303.07399, 2023.
4. G. Jocher, A. Chaurasia, J. Qiu, Ultralytics YOLOv8 (2023) and YOLO11 (2024) pose models, software releases; https://docs.ultralytics.com/models/yolo11 (no formal paper published, per Ultralytics).
5. D. Pavllo, C. Feichtenhofer, D. Grangier, M. Auli, "3D Human Pose Estimation in Video With Temporal Convolutions and Semi-Supervised Training," *CVPR 2019*, pp. 7753–7762.
6. W. Zhu, X. Ma, Z. Liu, L. Liu, W. Wu, Y. Wang, "MotionBERT: A Unified Perspective on Learning Human Motion Representations," *ICCV 2023*, pp. 15085–15099.
7. D. J. Berndt, J. Clifford, "Using Dynamic Time Warping to Find Patterns in Time Series," *AAAI Workshop on Knowledge Discovery in Databases (KDD-94)*, 1994.
8. S. Salvador, P. Chan, "Toward Accurate Dynamic Time Warping in Linear Time and Space," *Intelligent Data Analysis* 11(5):561–580, 2007.
9. R. Wu, E. J. Keogh, "FastDTW is Approximate and Generally Slower Than the Algorithm it Approximates," *IEEE TKDE* 34(8):3779–3785, 2022.
10. M. Cuturi, M. Blondel, "Soft-DTW: a Differentiable Loss Function for Time-Series," *ICML 2017*, PMLR 70.
11. R. Li, S. Yang, D. A. Ross, A. Kanazawa, "AI Choreographer: Music Conditioned 3D Dance Generation with AIST++," *ICCV 2021*. Dataset page: https://google.github.io/aistplusplus_dataset/ (annotation licence `VERIFY`).
12. S. Tsuchida, S. Fukayama, M. Hamasaki, M. Goto, AIST Dance Video Database, *ISMIR 2019*; terms: https://aistdancedb.ongaaccel.jp/terms_of_use/.
13. R. Li, J. Zhao, Y. Zhang, M. Su, Z. Ren, H. Zhang, Y. Tang, X. Li, "FineDance: A Fine-grained Choreography Dataset for 3D Full Body Dance Generation," *ICCV 2023*, pp. 10234–10243. Licence: https://github.com/li-ronghui/FineDance/blob/main/LICENSE.
14. P. Parmar, B. Morris, "Learning to Score Olympic Events," *CVPR Workshops 2017*, pp. 20–28.
15. D. P. W. Ellis, "Beat Tracking by Dynamic Programming," *Journal of New Music Research* 36(1):51–60, 2007.
16. B. McFee et al., "librosa: Audio and Music Signal Analysis in Python," *Proc. SciPy 2015*.
17. S. Böck, F. Korzeniowski, J. Schlüter, F. Krebs, G. Widmer, "madmom: A New Python Audio and Music Signal Processing Library," *ACM MM 2016*.
18. MediaPipe Pose Landmarker documentation (Google), Tasks API. `VERIFY` exact URL/access date when formatting.
19. Test clip: "Oroko Traditional Dancer" by Adesolive, Wikimedia Commons, CC BY-SA 4.0, https://commons.wikimedia.org/wiki/File:Oroko_Traditional_Dancer.webm.

(The 14 literature-review works of Phase 1 are items 1–8, 10–11 and 13–17; item 9 is the FastDTW critique cited within L8.)

---

## Appendices (suggested)
- A. FR traceability matrix (Phase 2 §7.3) · B. Database DDL (`docs/diagrams/phase2_schema.sql`) · C. API endpoint index ·
D. Test list · E. Windows setup commands (README) · F. Sample PDF report (`PLACEHOLDER` until generated on the laptop).
