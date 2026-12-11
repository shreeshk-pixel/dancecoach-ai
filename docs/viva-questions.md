# DanceCoach AI: 15 Likely Viva Questions (with short, honest answers)

**For:** Shreesh Kallapur · private study aid alongside `private/decision.md` and `private/flow.md`
**Number honesty:** measured numbers are from the build box (Intel Xeon, 8 logical cores, Linux, CPU only, MediaPipe PoseLandmarker lite). Laptop numbers and human-rating results are `PLACEHOLDER`.

---

### 1. Why MediaPipe PoseLandmarker over OpenPose / RTMPose / YOLO-Pose?
MediaPipe (BlazePose) is built for lightweight, on-device, single-person pose, so it runs on a laptop CPU, which the spec asks us to measure. It gives **33 landmarks including heels and foot index**, which help the Balance metric, while standard COCO-17 models (YOLO-Pose, standard RTMPose) stop at the ankles. It installs with `pip` and is **Apache-2.0**; OpenPose is licensed for academic/non-profit non-commercial use only and Ultralytics YOLO is AGPL-3.0. Trade-offs: it is single-person oriented, expects the head to be visible, and its depth is estimated. We use the current Tasks API because support for the legacy `mp.solutions.pose` ended on 1 Mar 2023. We did **not** measure accuracy differences between these models ourselves.

### 2. Why 2D hip-centred, torso-scaled coordinates instead of full 3D pose lifting?
Centring on the hip midpoint removes position differences, and dividing by torso length removes camera-distance and body-size differences. Joint **angles** are largely independent of proportions. This needs no second model, no PyTorch, and is easy to explain. The cost is that 2D depends on the camera viewpoint, and movements toward or away from the camera are under-represented. Mitigation: ask for a front-facing static camera. 3D lifting (VideoPose3D, MotionBERT) or MediaPipe world landmarks is future work. The `BODY_ROTATED` warning is in the database schema but **not implemented yet**.

### 3. Why Sakoe–Chiba constrained exact DTW as default instead of plain frame-by-frame or FastDTW?
Frame-by-frame (or uniform time scaling, which we used in 3A) compares unrelated moments when the learner starts late or dances at a different speed. DTW finds a non-linear alignment of corresponding movement phases and gives a warping path, from which we compute time lag. We use **exact** DTW inside a band that follows the slanted diagonal, with radius = max(15 % of the longer clip, 1 s). Clips are short (60 s at 15 FPS ≈ 900 frames), so exact DTW is cheap: DTW + all five metrics took 0.02–0.18 s for a 60 s clip on the box. The band also prevents pathological over-warping. FastDTW is an approximation, and Wu & Keogh (TKDE 2022) argue constrained exact DTW is often faster, so FastDTW is kept only as an option (`DTW_METHOD=fastdtw`). Honest gap: a direct "with DTW vs without DTW" score comparison for time-stretched clips was **not recorded**; what we measured is that time-stretched ×1.25 / ×0.8 clips score 91.9–94.8 after DTW.

### 4. How does each of the 5 metrics work and how are they combined?
`ramp(x, good, bad)` = 1 if x ≤ good, 0 if x ≥ bad, linear in between.
- **Posture (25 %):** for 9 joint angles, score the absolute learner–reference angle difference with a piecewise-linear curve using yellow/red bands (Beginner 15/30°, Intermediate 10/22°, Pro 6/15°); average over frames and joints.
- **Synchronization (20 %):** `100 × (0.5·ramp(normalised DTW distance) + 0.5·ramp(median |local lag|))`. Lag is measured against the tempo-normalised diagonal, so a uniformly faster clip is not punished twice.
- **Body movement (20 %):** average of pose cosine similarity of 8 unit limb-direction vectors and trajectory cosine of 0.2 s landmark displacements, each rescaled from a floor to 1.
- **Rhythm (15 %):** movement-speed peaks vs librosa beats: `raw = 100 × (0.6·mean peak hit + 0.4·beat recall)`, then `Rhythm = min(100, 100·raw_you / raw_reference)`.
- **Balance (20 %):** `100 × (0.4·ramp(RMS lateral hip-path deviation vs ref) + 0.3·ramp(mean excess torso lean) + 0.3·ramp(excess standing-ankle speed))`.
- **Overall:** weighted sum over available metrics. Custom weights are normalised to sum 1; if a metric is unavailable its weight is redistributed. Difficulty changes tolerances only.

All thresholds are `PLACEHOLDER`.

### 5. Why are your scoring thresholds marked `PLACEHOLDER` and how would you validate them with human dancers?
They were tuned only on three synthetic demo routines, so there is no evidence yet that, for example, a 10° band matches what a dancer or teacher would call "good". Validation plan (Phase 1 §3g): record 10–20 consented learner clips; have 5–10 raters score each clip 1–10 per aspect and overall; check inter-rater agreement (Krippendorff's alpha or ICC); compute Spearman and Pearson correlation between system and human scores with bootstrap confidence intervals; then adjust thresholds. **This study has not been done**, so scores are not validated against human judgement.

### 6. Why did mirrored symmetric moves still score 82–89 in your sanity tests, and how would you fix it?
For left/right alternating routines such as step touch, the mirrored version is almost the same motion shifted by half a cycle. DTW can absorb that shift, so Posture and Body movement stay high and mainly Synchronization drops (to about 43–50 for the symmetric synthetic routines). The system does raise `MIRRORED_SUSPECTED` (mirrored learner aligns ≥ 15 points better), and the mirrored real clip scored 54.94. Possible fixes: penalise large constant lags more strongly, use open-end or constrained DTW, add a direct left/right limb-assignment check, or lower the overall score when the mirror warning fires. None of these has been implemented.

### 7. How do you handle rhythm when a video has no audio or mismatched music?
Beat source order: uploaded music → the video's own audio → a regular grid at the routine's BPM → *Not available*. The BPM grid's phase is fitted to the learner's peaks, so it checks a steady pulse at the right tempo, not alignment to the real song, and the card says it is approximate. With no audio and no BPM, Rhythm is marked unavailable and its weight is redistributed. Rhythm is scored relative to the reference, so a perfect copy scores 100. Limits: beat tracking on real dance music has not been evaluated, beat trackers can make half/double-tempo errors, and velocity peaks are a crude accent detector.

### 8. How does your privacy-first architecture protect user videos?
- Processing happens on the local backend; the frontend only talks to `127.0.0.1`.
- The uploaded video and music are deleted when analysis ends unless the user opts in, and also on failure (tested).
- Result videos are skeletons on a dark canvas, with no camera pixels.
- The PDF is vector-only; `test_pdf_has_zero_raster_images` confirms no images.
- The optional Claude rewrite is off by default and sends only numeric metrics and short derived text.
- Live Coach frames are decoded in memory and never written to disk (tested).
- Upload filenames are discarded, and logs contain no bodies, filenames or media.

### 9. How do you prevent the LLM from hallucinating fake joint angles or scores?
The LLM never computes anything; it only rephrases template text that already contains the measured numbers. The request uses a Pydantic allow-list with `extra="forbid"`, and structured JSON is requested with forced tool use. Every number in a rewritten item must match a number in the text it replaces, within ±0.5; otherwise the rewrite is rejected and the offline templates are used. Any API error, timeout or missing key also falls back to templates. Limit: this is a heuristic. It blocks invented numbers but **cannot catch a wrong joint name**, so the UI labels the text as an AI rewrite. The real Claude API was only tested with a mocked transport.

### 10. Why SQLite + single-process worker instead of PostgreSQL + Celery/Redis?
The target is a single-user local app on a laptop for a mini project demo. SQLite needs no server, and one in-process worker thread avoids extra services and Windows `spawn` issues with process pools. The `JobQueue` interface lets us swap in Celery/RQ later. Trade-offs: one analysis at a time, and a crash in a native library would take down the API process (on restart, unfinished jobs are marked `SERVER_RESTARTED`).

### 11. Why did you not bundle AIST++ or FineDance videos in the repo?
Licence terms. AIST Dance DB (the source of AIST++ videos) is free for academic research but forbids redistribution and requires a commercial licence for product use; the AIST++ annotation licence is not stated separately (`VERIFY`). FineDance allows non-commercial scientific research only and forbids redistribution without written permission. So the repo ships three **synthetic** demo routines, and `build_reference_library.py --folder` lets licensed clips be ingested locally. Dataset files are gitignored.

### 12. How does your real-time WebSocket live mode work without saving webcam frames to disk?
The Live Coach tab draws webcam frames onto a hidden 320-px canvas, encodes them as JPEG (quality 0.7) and sends base64 over `WS /api/v1/live`, at most 8 fps with one frame in flight. The backend decodes the JPEG in memory with `cv2.imdecode`, runs MediaPipe in IMAGE mode, scores, and drops the image. It never opens a file. A test processes a real JPEG frame and checks that no file is added under `data/`. Scoring compares 9 joint angles with the closest reference pose within ±0.75 s of the expected time, which is a cheap stand-in for DTW. Limits: it can lock onto a similar pose at a different count in repetitive routines, has no music sync, and has only been build-checked in a browser, not clicked through.

### 13. What is the difference between your rule-based mistake classifier and a trained style classifier?
The **mistake classifier** applies 10 fixed rules to numbers the pipeline already measured (for example, an elbow more bent than the reference by more than the yellow band on at least 15 % of frames). It is deterministic and explainable, and each tag carries its evidence. Its "confidence" is rule-evidence strength, not a probability. The **style classifier** script (`train_style_classifier.py`) is a learned scikit-learn model (logistic regression, random forest or MLP) on 52 window features, with a train/test split **by sequence** and a confusion matrix. It has only been run on synthetic data; the 1.00 accuracy there only shows the script runs. No AIST++ training has been done, and ST-GCN/LSTM is future work.

### 14. How did you measure system performance, and does MediaPipe use your RTX 4050 GPU on Windows?
`backend/scripts/benchmark.py` times pose extraction and the full pipeline on a real 60.06 s clip and reports pose FPS and seconds of processing per minute of video, together with the CPU and OS. On the build box CPU (Intel Xeon, 8 logical cores, Linux, lite model): 85.5–89.6 FPS and 33.5–33.9 s per minute of video. **Laptop numbers: `PLACEHOLDER`**; run `python scripts\benchmark.py --runs 3` on the ASUS laptop. The pipeline is CPU-based. Whether the MediaPipe Python GPU delegate works on Windows is `VERIFY`, so we do not claim the RTX 4050 is used.

### 15. What are the biggest limitations of DanceCoach AI today and what would you build next?
**Limitations:** scores are not validated against humans and thresholds are placeholders; 2D viewpoint dependence; mirrored symmetric moves score 82–89; different moves score about 48–60 rather than near 0; demo references are synthetic; robustness tests are simulated; browser features are not yet checked on Windows; per-session deletion (FR33) is only partly implemented.
**Next:** 3D pose or lifting; angle/limb-direction DTW features; a stronger mirror penalty; a human-rating study and calibration; ST-GCN/LSTM style or mistake models trained within dataset licences; real reference routines recorded or licensed by us; mobile/edge deployment.
