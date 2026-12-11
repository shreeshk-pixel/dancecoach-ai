# DanceCoach AI: Presentation Outline (20 slides)

> **Review slide-by-slide text and diagrams before generating the `.pptx` deck.**
> No `.pptx` has been generated. After reviewing, tell the team which slides to change and give an explicit go-ahead.

**Project:** DanceCoach AI (AI-Based Dance Instructor) · **Presenter:** Shreesh Kallapur · Department of Information Science and Engineering
**Number honesty:** all measured numbers are from the build box (Intel Xeon, 8 logical cores, Linux, CPU only, MediaPipe PoseLandmarker lite). Windows laptop numbers, screenshots and human-rating results are `PLACEHOLDER`. Thresholds are `PLACEHOLDER`.

Design suggestion: dark navy background (#0B1026), purple (#7C3AED), pink (#FF5CA8) and teal (#2DD4BF) accents, matching the app theme tokens.

---

## Slide 1: Title
- **Slide Title:** DanceCoach AI: An AI-Based Dance Instructor
- **Key Bullets:**
  - Mini project, Department of Information Science and Engineering
  - Presented by: Shreesh Kallapur (USN `PLACEHOLDER`)
  - Guide: `PLACEHOLDER`
- **Visual / Diagram to Include:** App logo/title on dark navy background; `PLACEHOLDER` Landing page screenshot (optional).
- **Speaker Notes:** Good morning. I am Shreesh Kallapur, and my mini project is DanceCoach AI, a privacy-first virtual dance coach that compares a learner's dance video with a reference routine and explains what to improve.

## Slide 2: Problem Statement
- **Slide Title:** The Problem
- **Key Bullets:**
  - Practising alone gives no feedback on *what* differed from a professional
  - Learners need to know: which joint, at what time, by how much, early or late
  - Human instructors are not always available
  - Dance videos are personal, so privacy matters
- **Visual / Diagram to Include:** Simple illustration: learner watching a video with a question mark; `PLACEHOLDER` photo.
- **Speaker Notes:** When you learn dance from videos, nobody tells you which joint was wrong or when you were late. DanceCoach AI tries to give that specific feedback automatically, without sending your video anywhere.

## Slide 3: Objectives
- **Slide Title:** Objectives
- **Key Bullets:**
  - O1 Extract 2D pose locally
  - O2 Five 0–100 aspect scores + overall, documented formulas
  - O3 Handle tempo/length differences with DTW
  - O4 Specific, time-stamped feedback
  - O5 Privacy: local processing, deletion, numeric-only external calls
  - O6 Run on a normal laptop CPU with a usable web UI
- **Visual / Diagram to Include:** Six numbered objective cards.
- **Speaker Notes:** I defined six measurable objectives. Each one has a test or measurement attached, so I can show evidence rather than claims.

## Slide 4: Literature Review
- **Slide Title:** Related Work
- **Key Bullets:**
  - Pose: OpenPose (2017), BlazePose/MediaPipe (2020), RTMPose (2023), YOLO-Pose (2023/24)
  - 3D lifting: VideoPose3D (2019), MotionBERT (2023)
  - Alignment: DTW (1994), FastDTW (2007), Soft-DTW (2017)
  - Data: AIST++ (2021), FineDance (2023); AQA (2017); beat tracking: Ellis (2007), librosa (2015), madmom (2016)
- **Visual / Diagram to Include:** Compact table grouped by topic (14 works from `docs/phase1-analysis.md` §3b).
- **Speaker Notes:** Pose estimation and alignment are mature, but dance datasets were made for generation and have no quality labels. Action-quality models give one score without explaining why.

## Slide 5: Research Gap and Approach
- **Slide Title:** Gap and Our Approach
- **Key Bullets:**
  - Need: explainable, multi-aspect, tempo-robust, private, honest about validity
  - Approach: reference-based comparison, no trained scoring model
  - Pipeline: pose → normalise → DTW → 5 metrics → feedback → visualisation
- **Visual / Diagram to Include:** Horizontal pipeline flow diagram (7 boxes).
- **Speaker Notes:** The contribution is integration and explainability for learners. We compare against a reference with transparent formulas instead of training a black-box scorer.

## Slide 6: System Architecture
- **Slide Title:** Architecture
- **Key Bullets:**
  - React + Vite frontend ↔ FastAPI backend (REST + WebSocket)
  - Background worker runs the `dancecoach` pipeline
  - SQLite (7 tables) + local files for results and reference poses
  - Optional Claude API receives numbers only
- **Visual / Diagram to Include:** `docs/diagrams/01-architecture.svg`
- **Speaker Notes:** Everything runs on one computer. The browser talks only to the local backend, and the analysis pipeline is kept separate from the web layer so it can be tested on its own.

## Slide 7: Use Cases and Data Flow
- **Slide Title:** Users and Data Flow
- **Key Bullets:**
  - Actors: Learner, Admin, external LLM API
  - Learner: analyse, view results, track progress, download PDF
  - Admin: manage reference library
- **Visual / Diagram to Include:** `docs/diagrams/02-use-case.svg` and `docs/diagrams/03b-dfd-level1.svg` (side by side).
- **Speaker Notes:** The use-case diagram shows who does what. The level-1 data flow shows how the uploaded video moves through validation, pose extraction, scoring and cleanup.

## Slide 8: Analysis Pipeline
- **Slide Title:** From Video to Scores
- **Key Bullets:**
  - Validation: format (magic bytes), size, duration, light, person present
  - MediaPipe PoseLandmarker: 33 landmarks + visibility per frame
  - Preprocess: hip-centred, torso-scaled, smoothed, resampled to 15 FPS
  - Exact DTW in a slanted Sakoe–Chiba band
- **Visual / Diagram to Include:** `docs/diagrams/04-sequence.svg`
- **Speaker Notes:** The sequence diagram shows one analysis session. Normalisation removes position and size differences, and DTW lines up movements that happen at slightly different times.

## Slide 9: The Five Metrics
- **Slide Title:** Five Explainable Metrics
- **Key Bullets:**
  - Posture (25 %): joint-angle differences
  - Synchronization (20 %): DTW distance + local lag
  - Body movement (20 %): cosine similarity of limb directions and trajectories
  - Rhythm (15 %): movement-speed peaks vs librosa beats
  - Balance (20 %): hip sway, torso lean, standing-foot stability vs reference
  - Overall = weighted sum; Beginner / Intermediate / Pro change tolerances
- **Visual / Diagram to Include:** Five metric cards with weights; formula summary table from README.
- **Speaker Notes:** Each metric is a documented formula that outputs 0 to 100, and the app shows "How is this computed?" on every card. Difficulty changes how strict the tolerances are, not the weights. The thresholds are placeholders until calibrated with human ratings.

## Slide 10: Feedback and Visual Comparison
- **Slide Title:** Coaching Feedback
- **Key Bullets:**
  - Ranked, merged, time-stamped cues: joint, degrees, time
  - Offline rule-based by default; optional Claude rewrite (numbers only)
  - Side-by-side and ghost-overlay skeleton videos
  - Clickable problem timeline, slow-motion loop, body heatmap
- **Visual / Diagram to Include:** `PLACEHOLDER` Results dashboard screenshot and `PLACEHOLDER` ghost overlay screenshot.
- **Speaker Notes:** The coaching panel turns numbers into sentences such as which elbow was more bent and when. The videos show skeletons only, so no camera image of the learner is kept.

## Slide 11: Database and API Design
- **Slide Title:** Data Model and API
- **Key Bullets:**
  - 7 tables in 3NF: users, reference_routines, analysis_sessions, metric_scores, feedback, joint_stats, session_warnings
  - 28 core REST endpoints + 2 stretch endpoints (badges, live WebSocket)
  - Background jobs with status polling
- **Visual / Diagram to Include:** `docs/diagrams/06-er.svg` and `docs/diagrams/07-job-state.svg`.
- **Speaker Notes:** The database is normalised to third normal form. Analysis runs as a background job, and the frontend polls its status until it is done or failed.

## Slide 12: Privacy by Design
- **Slide Title:** Privacy First
- **Key Bullets:**
  - All video processing is local
  - Upload deleted after analysis unless the user opts in
  - Skeleton-only result videos; vector-only PDF (zero raster images, tested)
  - Optional LLM gets numeric metrics only (payload allow-list, tested)
- **Visual / Diagram to Include:** Privacy flow: upload → local analysis → delete; icons for "no cloud".
- **Speaker Notes:** Privacy is enforced in code and tested. The PDF test checks that no images are embedded, and the LLM test checks that the outgoing request contains only numeric fields.

## Slide 13: Web Application
- **Slide Title:** The Website
- **Key Bullets:**
  - Pages: Landing, Analyse, Results, Progress, Library, Login/Profile
  - Guest mode or accounts (Argon2id + JWT)
  - Dark navy/purple theme, responsive, loading/empty/error states
- **Visual / Diagram to Include:** `docs/diagrams/08-screen-map.svg` plus `PLACEHOLDER` screenshots of Landing, Analyse, Progress, Library.
- **Speaker Notes:** The website has six pages. Users can try it as a guest, and registered users get personal progress history and streaks.

## Slide 14: Stretch Features
- **Slide Title:** Stretch Features (Phase 3D)
- **Key Bullets:**
  - 10 explainable mistake tags (rule-based)
  - 8 badges and streaks
  - Voice read-aloud (browser Web Speech API)
  - Live Coach: webcam over WebSocket, frames never saved
  - Style-classifier training script (scikit-learn; not trained on real data)
- **Visual / Diagram to Include:** `PLACEHOLDER` Live Coach screenshot; badge grid `PLACEHOLDER`.
- **Speaker Notes:** After the core app passed its tests, I added stretch features. The mistake tags are rules on measured numbers, so each tag can be explained with its evidence.

## Slide 15: Testing
- **Slide Title:** Automated Testing
- **Key Bullets:**
  - 212/212 pytest tests pass (unit, integration, sanity, robustness, security)
  - Growth: 103 → 157 → 186 → 212 across phases 3A–3D
  - ruff lint clean; `npm run build` clean
- **Visual / Diagram to Include:** Bar chart of test counts per phase (103, 157, 186, 212).
- **Speaker Notes:** The test suite grew with each phase and all 212 tests pass on the build box. I re-ran it while writing the documentation and got the same result.

## Slide 16: Sanity and Robustness Results
- **Slide Title:** Does the Scoring Behave Sensibly?
- **Key Bullets:**
  - Identical vs itself: 100.0
  - Time-stretched ×1.25 / ×0.8: 91.9–94.8 after DTW
  - Different moves: 47.9–60.2
  - Mirrored: 65.1–88.7 (mirror warning raised)
  - Simulated low light, occlusion, distance, body proportions: 94.3–100.0
- **Visual / Diagram to Include:** Table or grouped bar chart of sanity scores.
- **Speaker Notes:** The sanity tests check expected behaviour: the same clip scores 100, a sped-up copy still scores high after DTW, and different moves score clearly lower. Mirrored symmetric moves are a known weakness I will mention in limitations.

## Slide 17: Performance
- **Slide Title:** Performance on CPU
- **Key Bullets:**
  - Build box CPU (Intel Xeon, 8 logical cores, Linux), lite model
  - Pose extraction: 85.5–89.6 FPS
  - End-to-end: 33.5–33.9 s per minute of video
  - Live mode: 22.3 ms per 320-px frame
  - Windows ASUS laptop: `PLACEHOLDER`
- **Visual / Diagram to Include:** Table with box results and a `PLACEHOLDER` laptop row.
- **Speaker Notes:** On the build box CPU, a one-minute video takes about 34 seconds end to end, including rendering both skeleton videos. I still need to measure my Windows laptop with the same benchmark script.

## Slide 18: Limitations
- **Slide Title:** Limitations
- **Key Bullets:**
  - Not validated against human judges; thresholds are placeholders
  - 2D pose depends on camera angle
  - Mirrored symmetric moves can score 82–89
  - Demo references are synthetic; rhythm fallback is approximate
  - Browser features not yet clicked through on Windows
- **Visual / Diagram to Include:** Simple list with warning icons.
- **Speaker Notes:** I want to be honest about limits. Scores measure similarity to a reference, the thresholds were tuned only on synthetic data, and some browser features still need a manual check on my laptop.

## Slide 19: Conclusion and Future Work
- **Slide Title:** Conclusion and Future Work
- **Key Bullets:**
  - End-to-end, explainable, private dance feedback system
  - Future: 3D pose / lifting, angle-based DTW, ST-GCN/LSTM on AIST++
  - Future: human-rating calibration, mobile/edge deployment
- **Visual / Diagram to Include:** Two-column "Done / Next" layout.
- **Speaker Notes:** DanceCoach AI meets its core goals with tested, explainable scoring and strong privacy. Next steps are 3D pose, better alignment features, learned models within dataset licences, and validation with human dancers.

## Slide 20: Thank You / Q&A
- **Slide Title:** Thank You
- **Key Bullets:**
  - Questions?
  - Demo: `PLACEHOLDER` (live demo or recorded walkthrough)
- **Visual / Diagram to Include:** `PLACEHOLDER` Results dashboard screenshot.
- **Speaker Notes:** Thank you for your attention. I am happy to take questions, and I can show a short demo of an analysis from upload to results.
