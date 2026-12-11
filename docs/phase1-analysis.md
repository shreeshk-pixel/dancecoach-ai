# DanceCoach AI: Phase 1, Full Analysis

**Project:** DanceCoach AI (AI-Based Dance Instructor), mini project by Shreesh Kallapur
**Phase:** 1 of (1 Analysis, 2 Design, 3 Implementation A–D, Documentation)
**Date:** 11 Dec 2026 (IST)
**Status:** Analysis only. No application code is written in this phase.

> Number honesty rule used throughout: this document contains **no measured results**. Every target number below is a *target* to be tested later, not a result. Performance or accuracy figures quoted from papers are the authors' own claims on their own hardware/benchmarks and are labelled that way. Unverified details are tagged `VERIFY`; placeholders are tagged `PLACEHOLDER`.

---

## Goal
Produce a complete, honest analysis of the DanceCoach AI problem before any design or code: define the problem and scope, survey the relevant literature with verified citations, identify the research/engineering gap, check feasibility (including Shreesh's Windows ASUS laptop with an RTX 4050 6 GB), write testable requirements, list risks with mitigations, and define how we will *prove* the system works.

## Assumptions
These are defaults chosen where the specification is ambiguous (rule 2.6 allows defaults if stated). Shreesh can override any of them.

| # | Assumption | Why |
|---|---|---|
| A1 | **Single dancer** per video, full body visible (head to feet), filmed roughly **front-facing** with a static camera. | MediaPipe Pose Landmarker is a single-person-oriented tracker; front view keeps left/right limbs separable and joint angles meaningful in 2D. |
| A2 | Input is a **recorded clip** (upload). Reference = a professional routine from the reference library. Webcam live mode is stretch (Phase 3D). | Matches Phase 3A–C plan in the spec. |
| A3 | Clip length **3 s to 120 s**; max upload size **200 MB**; formats MP4, MOV, AVI, WebM (anything OpenCV/FFmpeg can decode). | Keeps CPU processing time practical; limits are configurable. |
| A4 | "Trained on professional dance performances" is interpreted as **"references are professional performances"**. The MVP does **not train a scoring model**; it compares the learner's pose sequence with a professional reference using geometry and DTW. A learned style classifier is stretch (3D). | No labelled "dance quality" dataset is available to us; rule-based comparison is explainable for a viva and needs no training data. |
| A5 | Reference library is built from **our own recorded/licensed clips**, optionally augmented with AIST++-derived pose data **only if** its licence terms are satisfied (see 3d Legal). Demo clips shipped in the repo will be self-recorded. | Dataset licences restrict redistribution/commercial use (verified, see 3d). |
| A6 | Music for rhythm can come from (a) the audio track inside the reference video, (b) an uploaded music file, or (c) be absent, in which case the rhythm metric is **not computed** and its weight is redistributed. | Avoids inventing a beat when no music exists. |
| A7 | Development/testing on the box is Linux; **all user-facing setup commands target Windows** (PowerShell/Command Prompt) for Shreesh's ASUS laptop. | Spec requirement. |
| A8 | The optional LLM feedback uses the Claude API with **numeric metrics and derived text only**; the rule-based template works fully offline. If no API key is set, the LLM step is skipped automatically. | Privacy rule 2.5. |
| A9 | Scores are **relative similarity to a reference**, not an absolute judgement of "good dancing". The UI and report will say this. | "Good dance" is partly subjective (risk R5). |

## Plan
1. Define problem, scope, out-of-scope, and 6 measurable objectives (3a).
2. Verify citations (authors, year, venue, licence) via web search/fetch and build the literature table (3b).
3. Derive the research gap and our approach (3c).
4. Analyse feasibility across five dimensions (3d).
5. Write testable FR/NFR lists with priorities (3e).
6. List risks and mitigations (3f).
7. Define success criteria and an evaluation plan aligned with spec Section 7 (3g).
8. Self-review.

---

## 3a) Problem Definition, Scope, Out-of-Scope, Objectives

### Problem definition
Learners practising dance alone get no structured feedback on *what* they did differently from a professional: which joint, at what moment, by how much, and whether they were early or late to the beat. Human instructors are not always available. The problem: **given a learner's recorded dance video and a professional reference routine, automatically and privately compute interpretable similarity scores for posture, synchronization, body movement, rhythm and balance, and turn them into specific, time-stamped, constructive feedback and visual comparison.**

### Scope (in scope for Phases 3A–C)
- Upload of learner video; selection of a reference routine, difficulty (Beginner/Intermediate/Pro) and optional music.
- Local pose extraction (MediaPipe Pose Landmarker, 33 landmarks, with per-landmark confidence).
- Preprocessing: hip-centre translation, torso-length scaling, smoothing, interpolation of low-confidence gaps, fixed-FPS resampling.
- Temporal alignment with DTW (exact DTW with a Sakoe–Chiba band as default; FastDTW optional), warping path and time-lag output.
- Five 0–100 metrics (Posture, Synchronization, Body movement, Rhythm, Balance) and a weighted Overall score (default weights 25/20/20/15/20), with thresholds that vary by difficulty.
- Ranked, time-stamped textual feedback; optional LLM rewrite from numeric metrics only, with offline template fallback.
- Visualisation: side-by-side skeleton video, ghost overlay of the professional skeleton, red/yellow/green joint colouring, timeline of problem moments.
- Web app: FastAPI + SQLite backend with background jobs and status polling; React + Vite frontend with the pages in spec Section 6.
- Accounts (JWT), progress history, PDF report, reference library with admin upload (Phase 3C).
- Privacy: local processing, deletion of uploaded videos after analysis unless the user opts in.
- Tests: unit, sanity, robustness, CPU performance measurement.

### Out of scope (for the mini project, unless stretch goals pass)
- Multi-person / group dance and partner dance.
- Training a dance-quality scoring model (no labelled quality data available); any learned style/mistake classifier is stretch (3D) and will be reported with its own evaluation if built.
- Hand/finger detail, facial expression, and fine foot articulation beyond the foot landmarks MediaPipe provides.
- Judging artistic/expressive quality, musicality beyond beat alignment, or style authenticity.
- Mobile apps, cloud deployment at scale, payments.
- Real-time webcam coaching, voice feedback, badges/streaks gamification beyond simple progress charts: stretch (3D).
- Medical/physiotherapy or injury-prevention claims.

### Six measurable objectives
| ID | Objective | How it is measured (later, reproducibly) | Target (to verify, not a result) |
|---|---|---|---|
| O1 | Extract 2D pose from learner and reference videos locally. | Run `pose_extractor` on test clips; record fraction of frames with a detected pose and per-landmark confidence. | On clean, well-lit, full-body clips: pose detected in ≥ 90% of frames (target). Detection rate on hard clips to be reported as measured. |
| O2 | Score the five aspects plus overall on a 0–100 scale with documented formulas. | Unit tests for bounds and formulas; sanity tests (identical video vs itself ≈ 100). | All scores in [0, 100]; identical-video overall score ≥ 95 (target). |
| O3 | Handle tempo/length differences with DTW. | Sanity test: same video time-stretched (e.g. 0.8× and 1.25×) scored with and without DTW. | DTW-aligned score higher than unaligned frame-by-frame score, and still "high" (target; numbers reported after measurement). |
| O4 | Produce specific, time-stamped feedback naming joint, deviation and time. | Inspect feedback output for crafted error clips (e.g. one arm deliberately lowered); check the named joint/time matches the injected error. | Injected error is among the top-ranked feedback items (target). |
| O5 | Protect privacy: local processing, deletion after analysis, numeric-only external calls. | Test that upload files are removed after a session (unless opted in); inspect/mock outbound LLM request payload for absence of image/video data. | 100% of non-opted-in uploads deleted; 0 media bytes in outbound payload. |
| O6 | Run on a normal laptop CPU within a practical time, and provide a usable web UI. | Measure FPS and seconds per minute of video on CPU (box first, then Shreesh's laptop); manual UI check of pages and error states. | `PLACEHOLDER` time budget, to be set after the first CPU measurement; pages render with loading/empty/error states. |

---

## 3b) Literature Review Table

Citation verification: authors, year and venue were checked on 11 Dec 2026 against arXiv, CVF open access, publisher pages, or official project pages. Remaining uncertainties are tagged `VERIFY`.

| # | Work | Year | Contribution | Relevance to DanceCoach AI | Limitation |
|---|---|---|---|---|---|
| L1 | **OpenPose**: Cao, Simon, Wei, Sheikh, "Realtime Multi-Person 2D Pose Estimation Using Part Affinity Fields", CVPR 2017, pp. 7291–7299. Extended journal version: Cao, Hidalgo, Simon, Wei, Sheikh, IEEE TPAMI (arXiv:1812.08008, 2018). | 2017 | Bottom-up multi-person 2D pose using Part Affinity Fields; body, foot, hand and face keypoints in the full system. | Baseline reference for skeleton-based comparison; multi-person capable. | Heavier runtime; licensed for academic/non-profit non-commercial research only (CMU licence); more setup effort on Windows. |
| L2 | **BlazePose / MediaPipe Pose**: Bazarevsky, Grishchenko, Raveendran, Zhu, Zhang, Grundmann, "BlazePose: On-device Real-time Body Pose tracking", CVPR 2020 Workshop on CV for AR/VR (arXiv:2006.10204). | 2020 | Lightweight detector-tracker CNN giving 33 single-person landmarks, designed for on-device real-time use (fitness). | **Chosen MVP pose estimator**: 33 landmarks incl. feet (heel, foot index) useful for balance; CPU-friendly; pip-installable. | Single-person focus; assumes head visible for detection; 2D image landmarks are viewpoint dependent; depth (z) is estimated, not measured. Current API is the MediaPipe Tasks "Pose Landmarker"; legacy `solutions` API support ended 1 Mar 2023 (Google docs). |
| L3 | **RTMPose**: Jiang, Lu, Zhang, Ma, Han, Lyu, Li, Chen, "RTMPose: Real-Time Multi-Person Pose Estimation based on MMPose", arXiv:2303.07399. | 2023 | Top-down real-time pose with CSPNeXt backbone and SimCC keypoint classification. Authors report RTMPose-m at 75.8% AP on COCO. | Listed in spec as optional upgrade; strong accuracy/speed trade-off. | Top-down needs a person detector; MMPose/MMCV dependency stack is harder to install on Windows; standard models output COCO 17 keypoints (no feet detail unless whole-body model). |
| L4 | **YOLO-Pose** (Ultralytics YOLOv8-pose / YOLO11-pose): Jocher, Chaurasia, Qiu (YOLOv8, 2023); Jocher, Qiu (YOLO11, 2024). Software releases; Ultralytics states no formal paper was published. | 2023 / 2024 | Single-stage detection + 17 COCO keypoints, multi-person. | Candidate alternative; GPU-friendly. | 17 keypoints (no foot detail); AGPL-3.0 licence (copyleft obligations if distributed/served); heavier than MediaPipe on CPU. |
| L5 | **VideoPose3D**: Pavllo, Feichtenhofer, Grangier, Auli, "3D Human Pose Estimation in Video With Temporal Convolutions and Semi-Supervised Training", CVPR 2019, pp. 7753–7762. | 2019 | Lifts 2D keypoint sequences to 3D using dilated temporal convolutions. | Optional 3D upgrade to reduce viewpoint dependence. | Adds a second model and error source; needs 2D inputs in its expected keypoint format; depth ambiguity remains. |
| L6 | **MotionBERT**: Zhu, Ma, Liu, Liu, Wu, Wang, "MotionBERT: A Unified Perspective on Learning Human Motion Representations", ICCV 2023, pp. 15085–15099. | 2023 | Transformer pretrained on large motion data; supports 2D-to-3D lifting among other tasks. | Optional 3D upgrade candidate. | Heavier model; PyTorch dependency; extra complexity not needed for an MVP. |
| L7 | **Classical DTW**: Berndt, Clifford, "Using Dynamic Time Warping to Find Patterns in Time Series", AAAI Workshop on Knowledge Discovery in Databases (KDD-94), 1994. | 1994 | Dynamic-programming alignment of time series of different lengths/speeds. | Core of synchronization metric and alignment of all metrics. | O(N·M) time/space; can over-warp (pathological alignments) without constraints. |
| L8 | **FastDTW**: Salvador, Chan, "Toward Accurate Dynamic Time Warping in Linear Time and Space", Intelligent Data Analysis 11(5):561–580, 2007 (earlier workshop version 2004). | 2007 | Multi-level approximation of DTW claimed to be linear time/space. | Spec lists `fastdtw` as optional; provides a warping path quickly for long clips. | Approximate. Wu & Keogh, "FastDTW is Approximate and Generally Slower Than the Algorithm it Approximates", IEEE TKDE 34(8):3779–3785 (2022), argue constrained exact DTW is often faster and exact. Our clips are short, so exact banded DTW is feasible. |
| L9 | **Soft-DTW**: Cuturi, Blondel, "Soft-DTW: a Differentiable Loss Function for Time-Series", ICML 2017 (PMLR 70). | 2017 | Differentiable relaxation of DTW for use as a training loss. | Optional variant in spec; could be a smooth similarity measure. | Value depends on smoothing parameter; mainly useful when training models, which the MVP does not do. |
| L10 | **AIST++ / AI Choreographer**: Li, Yang, Ross, Kanazawa, "AI Choreographer: Music Conditioned 3D Dance Generation with AIST++", ICCV 2021. Dataset: 1,408 dance sequences, 10 genres, with music; built from the AIST Dance Video Database (Tsuchida, Fukayama, Hamasaki, Goto, ISMIR 2019). | 2021 | Large 3D dance motion dataset with music, multi-view video, 2D/3D keypoints (COCO 17) and SMPL motion. | Candidate source of professional reference motions / stretch style classifier data. | Built for dance *generation*, has no quality labels. **Licence caveat:** videos come from AIST Dance DB, which is free for academic research but requires contacting AIST for a commercial licence if used in a product/service, and prohibits redistribution. Annotation licence is not stated separately on the download page: `VERIFY`. |
| L11 | **FineDance**: Li, Zhao, Zhang, Su, Ren, Zhang, Tang, Li, "FineDance: A Fine-grained Choreography Dataset for 3D Full Body Dance Generation", ICCV 2023, pp. 10234–10243. | 2023 | 14.6 h of music-dance paired mocap data, full body incl. hands, 22 genres. | Possible reference motions with hand detail. | **Licence:** "non-commercial scientific research purposes" only; no redistribution to third parties without written permission (GitHub LICENSE). Mocap format (SMPL-H), not video; no quality labels. |
| L12 | **AQA**: Parmar, Morris, "Learning to Score Olympic Events", CVPR Workshops 2017, pp. 20–28. | 2017 | Predicts action-quality scores (diving, vault, figure skating) from C3D features with SVR/LSTM. | Shows the task family "score how well an action is performed"; motivates evaluation via correlation with human ratings. | Needs labelled scores; predicts a number without explaining *why*; sports-specific; small datasets. |
| L13 | **Beat tracking (librosa)**: Ellis, "Beat Tracking by Dynamic Programming", Journal of New Music Research 36(1):51–60, 2007. librosa: McFee et al., "librosa: Audio and Music Signal Analysis in Python", Proc. SciPy 2015. | 2007 / 2015 | Dynamic-programming beat tracker balancing onset strength and tempo regularity; implemented in librosa (`beat_track`). | Default beat source for the Rhythm metric. | Assumes roughly constant tempo; can make octave (half/double tempo) errors; accuracy drops on weak-beat music. |
| L14 | **madmom**: Böck, Korzeniowski, Schlüter, Krebs, Widmer, "madmom: A New Python Audio and Music Signal Processing Library", ACM MM 2016. Beat/downbeat model: Böck, Krebs, Widmer, "Joint Beat and Downbeat Tracking with Recurrent Neural Networks", ISMIR 2016. | 2016 | RNN + dynamic Bayesian network beat/downbeat tracking library. | Optional stronger beat tracker. | Extra dependency; RNN models; installation compatibility with current Python/NumPy on Windows must be checked: `VERIFY`. |

---

## 3c) Research Gap and Our Approach

**What exists.** Pose estimators are mature (L1–L4). DTW and its variants align sequences of different speeds (L7–L9). Dance datasets provide professional motion (L10–L11) but were built for *generation* and carry no quality labels. AQA methods (L12) predict a single score but need labelled data and do not explain errors. Beat trackers (L13–L14) locate beats in audio. Several student/prototype dance-comparison systems combine pose estimation with similarity measures (seen in search results; not reviewed in depth, so not cited as evidence).

**Gap.** For a learner, a useful coach must be (1) **explainable**: which joint, when, how much; (2) **multi-aspect**: posture, timing, movement shape, rhythm, balance, not one opaque number; (3) **robust to tempo and length differences**; (4) **private and runnable on a normal laptop**; (5) **honest about validity**, since no public labelled dataset of dance quality ratings is available to us.

**Our approach.** A transparent, reference-based pipeline:
1. MediaPipe Pose Landmarker → 33 landmarks + confidence per frame, locally.
2. Normalise (hip centre, torso length), smooth, fill short low-confidence gaps, resample to fixed FPS.
3. Align learner and reference with banded DTW; keep the warping path and per-frame lag.
4. Compute five interpretable metrics along the alignment, each mapped to 0–100 by documented formulas; weighted overall.
5. Rank the worst joints/time windows → template sentences ("left elbow about 25° lower than reference at 0:12"); optional LLM rewrites tone only, using numbers.
6. Render side-by-side / ghost overlay video with joint colouring and a problem-moment timeline.
7. Delete uploaded video unless the user opts in.

The novelty claimed is **integration and explainability for learners**, not a new pose model or a new alignment algorithm. We will not claim accuracy against human judgement until the human-rating protocol in 3g is actually run.

---

## 3d) Feasibility Analysis

### Technical
| Aspect | Assessment |
|---|---|
| Target machine | Shreesh's ASUS Windows laptop, NVIDIA RTX 4050 Laptop GPU (6 GB VRAM). Exact CPU model and RAM: `PLACEHOLDER` (Shreesh can fill in). |
| CPU baseline | MediaPipe Pose Landmarker is designed for on-device/real-time use (L2), so CPU inference is expected to be practical. **No FPS has been measured yet**; it will be measured in Phase 3 (spec Section 7). The spec requires CPU performance numbers, so CPU is the baseline even though a GPU exists. |
| GPU | Optional acceleration only. Python MediaPipe GPU delegate availability on Windows: `VERIFY`. The RTX 4050 would mainly help stretch models (RTMPose, MotionBERT, ST-GCN), which fit easily in 6 GB for inference at small batch sizes (to be confirmed by measurement). |
| Python | MediaPipe 1.3.0 on PyPI ships a Windows x86-64 wheel tagged `py3-none` (checked on PyPI, 11 Dec 2026). Supported Python versions on Windows: `VERIFY` in Phase 3A; we will pin a version known to work. |
| DTW cost | A 60 s clip resampled to 15 FPS ≈ 900 frames; exact DTW needs about 810k cell updates. A vectorised/NumPy or compiled implementation should handle this comfortably, but a pure-Python loop may be slow; runtime will be measured. Banded DTW reduces the work further. |
| Stack | FastAPI, SQLAlchemy, SQLite, React/Vite, librosa, OpenCV are all cross-platform and pip/npm installable on Windows. FFmpeg may be needed for audio extraction/video encoding: bundle via a pip package or document install. |
| Development box | The Linux box (8 CPU cores, 15 GB RAM, no GPU) can run unit tests and CPU benchmarks, but those numbers are **box numbers**, not laptop numbers; laptop numbers must be measured by Shreesh or clearly labelled. |

### Economic
- All core libraries are free/open source (MediaPipe Apache-2.0, OpenCV, NumPy, SciPy, librosa ISC, FastAPI, React).
- SQLite needs no server.
- Optional Claude API usage costs money per request; it is optional, and the template fallback is free. Expected cost for a demo: small, but exact pricing `VERIFY` at time of use.
- No paid datasets required if self-recorded reference clips are used.
- Hardware: existing laptop is sufficient; no purchase needed.

### Operational
- Single-user local deployment for demo; Docker Compose optional for reproducibility.
- Users need guidance on filming (full body, front view, good light, static camera); the UI will show these tips and clear error messages.
- Admin uploads reference routines and metadata (style, BPM, difficulty).
- Maintenance: pinned dependencies; model file for Pose Landmarker must be downloaded once (needs internet at setup, not at analysis time).

### Schedule
The spec does not give a deadline. Proposed relative plan (durations are estimates, `PLACEHOLDER` until Shreesh confirms a deadline):

| Stage | Relative effort |
|---|---|
| Phase 1 Analysis | done in this document |
| Phase 2 Design | ~10% |
| Phase 3A MVP | ~25% |
| Phase 3B DTW, rhythm, balance, dashboard | ~25% |
| Phase 3C feedback, auth, progress, PDF, library | ~20% |
| Phase 3D stretch (only if A–C pass) | ~10% |
| Documentation, evaluation, viva prep | ~10% |

### Legal / Ethical
| Topic | Finding / decision |
|---|---|
| Video privacy | Videos can identify people. Process locally; store uploads in a temp folder; delete after analysis unless the user opts in (spec rule 2.5). Store only derived pose JSON and scores for history. |
| Consent | Users should confirm they have consent from anyone appearing in an uploaded video; UI notice. Minors may use the app only with guardian involvement (notice). |
| External APIs | Never send video/frames/landmarks video to external APIs; send only numeric metrics and short derived text. Document what is sent. Provide an offline mode. |
| AIST++ / AIST Dance DB | AIST Dance DB terms (checked 11 Dec 2026): free for academic research by institutions, companies and individuals; if the database or outputs (results, models, systems) are used in a product or service, a commercial licence from AIST is required; redistribution prohibited; attribution required ("AIST Dance Video Database"/"AIST Dance DB"). The AIST++ download page tells users to agree to the AIST Dance DB terms for videos. AIST++ annotations are now hosted as GitHub release assets (v1.0); their separate licence is not stated there: `VERIFY`. A college mini project demo is plausibly "academic research", but publishing derived pose data publicly should be avoided. |
| FineDance | Licence (GitHub LICENSE, checked): non-commercial scientific research, non-commercial education or artistic projects only; no sharing/distribution to third parties without written permission. Usable for private academic experiments; do **not** commit its data to a public repo. |
| Pose model licences | MediaPipe: Apache-2.0 (permissive). OpenPose: academic/non-profit non-commercial only. Ultralytics YOLO: AGPL-3.0. This favours MediaPipe for a project that may be published. |
| LLM data handling | Send minimal numeric data; no names, emails or video; API key only in `.env` (never committed). Check provider's data-retention terms before use: `VERIFY`. |
| Music copyright | Reference music may be copyrighted; do not redistribute copyrighted audio with the project. |
| Fairness | Pose models may perform differently across body types, clothing and skin tones; we will test robustness across available clips and state limits honestly. |

---

## 3e) Requirements

Priority: **Must** = needed for a working mini project demo; **Should** = important, planned in 3B/3C; **Could** = stretch.

### Functional Requirements
| ID | Requirement | Testable acceptance criterion | Priority | Planned phase |
|---|---|---|---|---|
| FR1 | User can upload a learner dance video (MP4/MOV/AVI/WebM) via the Analyse page. | Upload of a valid MP4 returns a session/job id; file stored in temp folder. | Must | 3A |
| FR2 | System validates uploads: format, size limit, decodability, duration range, readable frames. | Invalid format, > limit size, < min or > max duration each return a specific error code/message (see FR27). | Must | 3A |
| FR3 | User can select a reference routine from the reference library. | Selected routine id is attached to the session; unknown id → 404. | Must | 3A |
| FR4 | User can choose difficulty: Beginner / Intermediate / Pro. | Each mode applies its configured thresholds; default Intermediate. | Should | 3B |
| FR5 | User can optionally supply music (from reference audio, uploaded audio, or none). | With no audio, rhythm is reported as "not available" and weights are renormalised. | Should | 3B |
| FR6 | System extracts 33 pose landmarks with confidence per frame for learner and reference videos, locally. | Output JSON/array has frames × 33 × (x, y, z, visibility); no network call during extraction. | Must | 3A |
| FR7 | System detects "no person" / mostly-undetected videos and stops with a clear message. | Clip with no person → error "no person detected"; clip with detection below threshold → warning or error. | Must | 3A |
| FR8 | System warns about low light / low visibility. | Artificially darkened clip triggers a low-visibility warning in results. | Should | 3B |
| FR9 | Preprocessing: centre on hip midpoint, scale by torso length. | Unit test: translated/scaled copies of a pose give identical normalised pose (within tolerance). | Must | 3A |
| FR10 | Preprocessing: smoothing (Savitzky–Golay or One Euro), interpolation of short low-confidence gaps, resampling to fixed FPS. | Unit tests: jitter reduced after smoothing; short gaps filled; output frame count matches target FPS × duration. | Must | 3A |
| FR11 | DTW alignment of learner and reference pose sequences; output warping path, normalised DTW distance and per-frame time lag. | Unit test: identical sequences give diagonal path and zero lag; shifted sequence gives lag ≈ shift. | Must | 3B |
| FR12 | Posture score (0–100) from joint-angle differences (spine, shoulders, elbows, knees). | Unit tests for angle maths; identical pose → ~100; perturbed joint lowers score. | Must | 3A |
| FR13 | Synchronization score (0–100) from DTW distance and lag. | Unit test: time-shifted copy scores lower on lag component; bounds hold. | Must | 3B |
| FR14 | Body-movement score (0–100) from cosine similarity of pose vectors and limb trajectories. | Unit test: identical → ~100; mirrored/different move lower. | Must | 3B |
| FR15 | Rhythm score (0–100) comparing learner movement velocity peaks with music beats (librosa). | Unit test with synthetic beats and synthetic velocity peaks at known offsets. | Should | 3B |
| FR16 | Balance score (0–100) from hip sway, torso lean and standing-foot stability. | Unit test: added lateral hip oscillation lowers balance score. | Should | 3B |
| FR17 | Overall score = configurable weighted sum (default 25/20/20/15/20); all scores clipped to [0, 100]. | Unit test: weights sum check, default weights, bounds. | Must | 3A (angle-only), 3B (full) |
| FR18 | Feedback engine ranks worst joints and timestamps and produces specific text with joint, deviation and time. | For a clip with an injected elbow error, feedback lists that elbow with a timestamp near the error. | Should | 3C |
| FR19 | Optional LLM rewrite of feedback in a friendly coaching tone using structured JSON output; only numeric metrics/derived text sent. | Mocked API call payload contains no image/video/base64 media; output parsed from JSON schema. | Could | 3C |
| FR20 | Rule-based template feedback works offline when LLM is disabled or fails. | With no API key or simulated API error, feedback is still returned from templates. | Must | 3C |
| FR21 | Generate side-by-side video (learner vs reference) with skeletons drawn. | Output video file exists, playable, shows both skeletons. | Must | 3A |
| FR22 | Generate ghost overlay of professional skeleton on the learner video, aligned via DTW, with red/yellow/green joint colouring by deviation. | Output video exists; joint colours change with deviation thresholds (checked on synthetic data). | Should | 3B |
| FR23 | Results dashboard: score gauge, five metric cards, video player, clickable timeline of problem moments, body-diagram heatmap, coaching panel. | Manual UI test checklist; clicking a timeline marker seeks the video. | Should | 3B/3C |
| FR24 | Slow-motion loop of a selected problem segment. | Selecting a timeline segment plays it slowed down. | Could | 3B |
| FR25 | Background processing with job status polling. | POST returns job id immediately; GET status moves queued → processing → done/failed with progress. | Must | 3A |
| FR26 | Delete uploaded learner video after analysis unless the user opted in to keep it. | After completion, file absent from temp folder when opt-in is false; present when true. | Must | 3A |
| FR27 | Clear failure messages: no person detected, low light, video too short, unsupported format, file too large. | Each case returns its documented error code and user-facing message. | Must | 3A |
| FR28 | User registration, login and profile with JWT auth. | Register/login returns token; protected endpoints reject missing/invalid token with 401. | Should | 3C |
| FR29 | Progress tracking: history of sessions and score charts over time. | After several sessions, Progress page lists them with scores and dates. | Should | 3C |
| FR30 | Download PDF report of a session. | PDF generated containing scores, feedback and session metadata; no video frames unless opted in (`VERIFY` design choice in Phase 2). | Should | 3C |
| FR31 | Reference library: list routines with metadata (style, BPM, difficulty); admin upload of new reference videos. | Non-admin upload → 403; admin upload creates routine and extracts reference pose. | Should | 3C |
| FR32 | Script to build the reference library from a folder of videos (pose JSON + metadata). | Running the script on a folder produces library entries and metadata file. | Should | 3C |
| FR33 | User can delete their stored sessions/data. | Delete removes session rows and any retained files. | Should | 3C |
| FR34 | Show metric formulas and weights in the UI (explainability). | Results page has an "How scores are computed" section matching README formulas. | Should | 3B |
| FR35 | Stretch: real-time webcam mode. | Live skeleton and running score in browser/app. | Could | 3D |
| FR36 | Stretch: style classifier (ST-GCN/LSTM) trained on AIST++ with confusion matrix. | Training/eval script outputs confusion matrix from real run. | Could | 3D |
| FR37 | Stretch: badges/streaks and voice feedback. | Feature visible and working in UI. | Could | 3D |

### Non-Functional Requirements
| ID | Requirement | Testable acceptance criterion | Priority |
|---|---|---|---|
| NFR1 | **Privacy:** all video processing happens locally; no video, frames or landmark streams sent to external services. | Network inspection / mocked client shows no media in outbound requests; only optional LLM call with numeric data. | Must |
| NFR2 | **Privacy:** uploaded videos deleted after analysis unless opted in; temp files cleaned on failure too. | Automated test for success and failure paths. | Must |
| NFR3 | **Performance:** report CPU FPS and seconds per minute of video; processing time acceptable for demo clips. | Benchmark script outputs table; budget `PLACEHOLDER` until first measurement. | Must |
| NFR4 | **Usability:** clear filming instructions and error messages; loading/empty/error states on every page. | UI checklist review. | Must |
| NFR5 | **Accessibility:** accessible colour contrast, keyboard navigation, text alternatives; red/yellow/green also encoded by labels/shapes, not colour alone. | Contrast check with a tool; keyboard tab-through. | Should |
| NFR6 | **Responsiveness:** UI usable on laptop and mobile widths. | Manual check at common viewport widths. | Should |
| NFR7 | **Portability:** runs on Windows (ASUS laptop) with documented commands; also Linux. | Fresh setup on Windows following README succeeds. | Must |
| NFR8 | **Reproducibility:** pinned requirements, fixed random seeds where relevant, documented formulas. | `requirements.txt` pinned; README lists formulas; repeated run on same input gives same scores. | Must |
| NFR9 | **Maintainability:** modular pipeline (one module per stage), type hints, docstrings, logging. | Code review checklist; lint pass. | Must |
| NFR10 | **Testability:** unit tests with pytest covering angle maths, normalisation, DTW, each metric, score bounds. | `pytest` runs and passes; coverage reported as measured. | Must |
| NFR11 | **Security:** passwords hashed; JWT secret and API keys in `.env`; upload file-type/size checks; path traversal prevented; admin-only routes protected. | Tests for auth failures and malicious filenames. | Should |
| NFR12 | **Robustness:** degraded inputs (low light, partial occlusion, distance, body size) produce either a result with warnings or a clear error, never a crash. | Robustness test suite. | Must |
| NFR13 | **Explainability:** every score traceable to documented formula; feedback references specific joints and times. | Review of README/UI vs code. | Must |
| NFR14 | **Reliability of optional services:** LLM failure falls back to templates without failing the session. | Simulated API failure test. | Must |
| NFR15 | **Legal compliance:** dataset-derived data used only within licence terms; attribution included. | Repo check: no AIST++/FineDance raw data committed publicly. | Must |
| NFR16 | **Storage efficiency:** store derived pose/metrics, not raw video, for history. | DB/file inspection after sessions. | Should |

---

## 3f) Risks and Mitigations

| ID | Risk | Impact | Mitigation |
|---|---|---|---|
| R1 | **Camera angle** differs from reference (side/oblique view, tilted phone). | 2D joint angles and positions distort; scores drop unfairly. | Require/guide front-facing static camera; detect strong body rotation via shoulder-width ratio and warn; use angle-based metrics (less sensitive than raw positions); optional 3D world landmarks / 3D lifting later; report warning in results. |
| R2 | **Occlusion** (arms crossing body, loose clothing, props, cropped feet). | Wrong landmark positions, jitter. | Use per-landmark visibility; ignore low-confidence landmarks in metrics; interpolate short gaps; warn if too many frames are low-confidence; require full body in frame. |
| R3 | **Lighting** (low light, backlight). | Missed detections, noisy landmarks. | Measure frame brightness; warn "low light"; optional brightness/contrast normalisation before pose; robustness test with darkened clips. |
| R4 | **Body proportions** differ between learner and professional. | Position-based comparisons biased. | Normalise by torso length and centre at hips; prefer joint angles (proportion-invariant) for posture; compare limb *directions* (unit vectors) for movement. |
| R5 | **Subjectivity of "good" dance.** | Score may disagree with human judgement; style variation penalised. | Present scores as similarity to the chosen reference; difficulty modes change tolerance; document formulas; validate via human-rating correlation (3g) and report honestly if not validated. |
| R6 | **Different clip lengths / speeds.** | Frame-by-frame comparison misaligns. | Resample to fixed FPS; DTW alignment; normalise DTW distance by path length; handle leading/trailing idle time by trimming low-motion segments (design decision in Phase 2); limit extreme length ratios and warn. |
| R7 | **Music mismatch** (learner dances to different song/tempo, or no audio; beat tracker octave errors). | Rhythm score meaningless. | Use the reference routine's known music/BPM when available; if learner audio differs, compare learner motion beats to reference music beats mapped through DTW; if no music, mark rhythm "not available" and renormalise weights; sanity-check tempo against metadata BPM. |
| R8 | **Mirroring** (learner faces camera like a mirror, or video is mirrored). | Left/right swapped → low scores despite correct move. | Detect mirroring by comparing normal vs left-right-swapped alignment; offer "mirror mode" toggle; warn. |
| R9 | **Multiple people** in frame. | Wrong person tracked. | `num_poses` > 1 detection to warn; choose the largest/most central person; instruct single dancer. |
| R10 | **DTW over-warping** hides timing errors or matches wrong moves. | Inflated synchronization scores. | Sakoe–Chiba band; report lag separately; penalise lag in synchronization score. |
| R11 | **FastDTW approximation** gives suboptimal path; and may not be faster (Wu & Keogh 2022). | Alignment errors, slower runs. | Default to exact banded DTW; keep FastDTW optional; compare both in tests. |
| R12 | **Privacy leak** (videos retained, sent to LLM, or logged). | Ethical/legal harm. | Temp storage, deletion job incl. failure paths, numeric-only LLM payload test, no media in logs. |
| R13 | **Resource limits** (long/high-res videos, CPU-only). | Slow processing, memory spikes. | Size/duration limits, downscale frames before pose, resample FPS, background jobs with progress. |
| R14 | **Dependency/installation issues on Windows** (MediaPipe version/Python version, FFmpeg, madmom). | Setup failure during demo. | Pin versions after testing; prefer librosa; document Windows commands; Docker Compose fallback. |
| R15 | **Dataset licence violation** if AIST++/FineDance data is redistributed. | Legal issue, takedown. | Use self-recorded clips for shipped demos; keep dataset data local; attribute sources. |
| R16 | **Score calibration** (mapping raw differences to 0–100) is arbitrary. | Scores too harsh or too lenient. | Make mapping parameters configurable; calibrate using sanity tests and, if collected, human ratings; document chosen values. |

---

## 3g) Success Criteria and Evaluation Plan

### Success criteria
- All **Must** FRs implemented and passing their acceptance tests.
- Unit tests pass for angle maths, normalisation, DTW alignment, each metric, and score bounds.
- Sanity tests behave as expected (below).
- Robustness tests never crash and produce warnings/errors as designed.
- CPU performance measured and reported (box and, if possible, Shreesh's laptop, labelled separately).
- Privacy checks pass (deletion, numeric-only outbound payload).
- Human-rating validation: either performed with real ratings, or explicitly reported as **not validated**.

### Evaluation plan (spec Section 7)
| Category | Test | Procedure | Reported as |
|---|---|---|---|
| Unit | Angle maths | Known geometric configurations (e.g. straight arm = 180°, right angle = 90°). | pass/fail + measured values |
| Unit | Normalisation | Translate/scale a pose; check invariance. | pass/fail |
| Unit | DTW | Identical, shifted, stretched synthetic sequences. | path, lag, distance |
| Unit | Each metric + bounds | Synthetic poses with controlled perturbations; random inputs for bounds. | pass/fail, score ranges |
| Sanity S1 | Identical video vs itself | Same clip as learner and reference. | overall and per-metric scores (expect ≈100) |
| Sanity S2 | Time-stretched video | Speed up/slow down the same clip (e.g. 0.8×, 1.25×) with FFmpeg; compare with and without DTW. | scores both ways |
| Sanity S3 | Different / mirrored move | Different routine, or left-right mirrored clip. | scores (expect lower for different move; mirrored depends on mirror handling) |
| Robustness | Low light | Darken frames (e.g. brightness ×0.3). | detection rate, warnings, scores |
| Robustness | Partial occlusion | Overlay a box on part of the body, or use a real occluded clip. | detection/confidence, warnings |
| Robustness | Camera distance | Crop/pad or resize to simulate nearer/farther camera. | scores vs original |
| Robustness | Body size | Use clips of people with different builds if available; otherwise scale simulation and state limitation. | scores, notes |
| Performance | CPU throughput | Time pose extraction and full pipeline on clips of known length; compute FPS and s per minute of video; record hardware. | table with hardware + method |
| Human validation | Correlation with ratings | See protocol below. | Spearman/Pearson correlation with confidence caveats, or "not validated" |

### Human-rating correlation protocol (5–10 raters)
1. Collect a small evaluation set: e.g. 10–20 learner clips across 2–3 routines, with consent. `PLACEHOLDER` until recorded.
2. Prepare a rating sheet: each rater scores each clip 1–10 on the five aspects and overall, with written definitions of each aspect, watching reference and learner side by side.
3. Recruit 5–10 raters (classmates; dance experience noted). Keep raters anonymous (R1, R2…).
4. Aggregate ratings per clip (mean and median); measure inter-rater agreement (e.g. Krippendorff's alpha or ICC) to see whether humans agree.
5. Compute Spearman rank correlation (and Pearson) between system scores and aggregated human ratings, per metric and overall, with bootstrap confidence intervals.
6. Report sample size, rater count, agreement, correlations and limitations honestly. With ~10–20 clips, correlations are noisy; state this.
7. If this is not carried out, the report will state: **"Scores have not been validated against human judgement."**

No values are reported here because no tests have been run.

---

## What Was Built
- This Phase 1 analysis document: `docs/phase1-analysis.md`.
- Private viva prep initialised: `private/decision.md`, `private/flow.md` (not for public GitHub).
- No application code (as required for Phase 1).

Folder tree at end of Phase 1:
```
dancecoach-ai/
├── MASTER_PROMPT.md
├── docs/
│   └── phase1-analysis.md
└── private/
    ├── decision.md
    └── flow.md
```

## How to Review / Verify
1. Open `docs/phase1-analysis.md` and check sections 3a–3g are present.
2. Count objectives in 3a (should be 6), and FR/NFR rows in 3e.
3. Spot-check citations against the linked sources:
   - OpenPose: https://openaccess.thecvf.com/content_cvpr_2017/html/Cao_Realtime_Multi-Person_2D_CVPR_2017_paper.html
   - BlazePose: https://arxiv.org/abs/2006.10204
   - RTMPose: https://arxiv.org/abs/2303.07399
   - YOLO pose: https://docs.ultralytics.com/models/yolo11
   - VideoPose3D: https://openaccess.thecvf.com/content_CVPR_2019/html/Pavllo_3D_Human_Pose_Estimation_in_Video_With_Temporal_Convolutions_and_CVPR_2019_paper.html
   - MotionBERT: https://openaccess.thecvf.com/content/ICCV2023/html/Zhu_MotionBERT_A_Unified_Perspective_on_Learning_Human_Motion_Representations_ICCV_2023_paper.html
   - FastDTW: https://cs.fit.edu/~pkc/FastDTW/
   - Soft-DTW: https://proceedings.mlr.press/v70/cuturi17a.html
   - AIST++: https://google.github.io/aistplusplus_dataset/ ; AIST Dance DB terms: https://aistdancedb.ongaaccel.jp/terms_of_use/
   - FineDance: https://openaccess.thecvf.com/content/ICCV2023/html/Li_FineDance_A_Fine-grained_Choreography_Dataset_for_3D_Full_Body_Dance_ICCV_2023_paper.html ; licence: https://github.com/li-ronghui/FineDance/blob/main/LICENSE
   - AQA: https://openaccess.thecvf.com/content_cvpr_2017_workshops/w2/html/Parmar_Learning_to_Score_CVPR_2017_paper.html
   - Ellis beat tracking: https://www.tandfonline.com/doi/full/10.1080/09298210701653344
   - madmom: https://dl.acm.org/doi/10.1145/2964284.2973795
4. Confirm there are no claimed results or accuracy numbers presented as measured.
5. Confirm no application code exists yet.

## Self-Review & Known Issues
- **No measurements yet.** All targets are unverified goals; performance on the RTX 4050 laptop is unknown until run there.
- **Remaining `VERIFY` tags:** AIST++ annotation licence (not stated separately from video terms); MediaPipe GPU delegate on Windows Python; MediaPipe 1.3.0 supported Python versions on Windows; madmom compatibility with current Python/NumPy on Windows; Claude API pricing and data-retention terms; whether PDF reports may embed frames.
- **PLACEHOLDERs:** laptop CPU/RAM model; performance time budget; project deadline; human-rating dataset.
- **DTW choice revised vs spec wording:** spec says "fastdtw (optional Soft-DTW)". Because clips are short and FastDTW is approximate (and reportedly often slower than constrained exact DTW, Wu & Keogh 2022), we propose exact banded DTW as default with FastDTW optional. To be confirmed in Phase 2/3B by measuring both.
- **MediaPipe API:** use the current Tasks Pose Landmarker API, not the legacy `mp.solutions.pose`, whose support ended 1 Mar 2023.
- **Rhythm without audio:** policy defined (mark unavailable, renormalise weights) but exact behaviour needs design in Phase 2.
- **Mirroring and multi-person** were added as extra risks beyond the spec list.
- **Literature depth:** dance-specific coaching systems appeared in search but were not reviewed in depth; if the report needs them, they must be read and verified first.
- Spec rule 2.2 says to stop after each phase; Shreesh later instructed that all phases be executed without waiting for "continue", so work proceeds to Phase 2.
