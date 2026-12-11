# DanceCoach AI: Phase 2, Design

**Project:** DanceCoach AI (AI-Based Dance Instructor), mini project by Shreesh Kallapur
**Phase:** 2 of (1 Analysis, 2 Design, 3 Implementation A–D, Documentation)
**Date:** 11 Dec 2026 (IST)
**Status:** Design only. **No application code is written in this phase.** The only non-document artefacts are the rendered diagram files in `docs/diagrams/` (generated from the Mermaid blocks below).

> **Number honesty rule (unchanged from Phase 1).** This document contains **no measured results**. Every number in a JSON example is an *illustrative placeholder showing the shape of a field*, not an outcome. Every threshold, band width, weight-curve constant, or limit that has not been calibrated is tagged `PLACEHOLDER` and will be calibrated by tests in Phase 3. Unconfirmed external facts are tagged `VERIFY`.

---

## Goal
Turn the Phase 1 requirements (FR1–FR37, NFR1–NFR16, risks R1–R16) into a complete, reviewable design that Phase 3A can implement without re-deciding anything: architecture, behaviour (use cases, data flow, sequence), structure (classes, database), contracts (REST API), user interface (wireframes), and a traceability matrix proving every requirement has a module, an endpoint (where applicable), a UI screen (where applicable) and a test.

## Assumptions
Phase 1 assumptions A1–A9 still apply. Additional design-level defaults chosen here (rule 2.6: choose a sensible default and say so):

| # | Assumption / default | Why |
|---|---|---|
| B1 | **Single machine, single user at a time** is the deployment target (Shreesh's Windows laptop; demo room). Multi-user is supported by the schema and JWT but throughput is not a goal. | Mini project; SQLite + one worker is enough. |
| B2 | **Auth modes:** `AUTH_MODE=off` for Phases 3A–3B (all requests act as a seeded `demo` guest user) and `AUTH_MODE=jwt` from 3C. A **guest/demo mode** (`POST /auth/guest`) stays available under JWT mode so the app can be shown without registering. | Lets 3A/3B be built and tested before 3C auth lands, with no schema change. |
| B3 | **Database schema is created once, in full, in Phase 3A** (all 7 tables). Later phases populate more tables but do not alter the schema. | Avoids migrations in a mini project. |
| B4 | **Frontend language: JavaScript (JSX), not TypeScript.** | Shreesh knows "a bit of JavaScript"; fewer new concepts. JSDoc comments give light typing. |
| B5 | **All times in the API are milliseconds on the learner's original video timeline** unless the field name says `ref_`. Timestamps for records are ISO-8601 UTC. | One unambiguous clock for the timeline, seek and feedback. |
| B6 | **Pipeline internal FPS** = 15 (config `TARGET_FPS`, from Phase 1 flow). Reference poses are stored at the same FPS. | Keeps DTW cost small and comparable. |
| B7 | **Reference routines are processed once at ingestion**; the pose JSON, beat times and metadata are stored; learner analysis never re-runs pose extraction on the reference. | Halves processing time per request. |
| B8 | Rendered result videos contain **no raw pixels of the learner unless the user opted in** (`retain_video`). See D10 (PDF) and D9/§Privacy design. | Resolves the Phase 1 open question on output-video retention. |
| B9 | **One active analysis job per user** (`MAX_ACTIVE_JOBS_PER_USER=1`) and **one worker process** (`WORKER_COUNT=1`). | Prevents CPU oversubscription on a laptop. |
| B10 | Initial numeric thresholds in this document are **design parameters**, all marked `PLACEHOLDER`, and live in one config module so Phase 3 tests can calibrate them. | Rule 2.3. |

## Plan
1. Fix the architecture and folder layout (Sections 1–2).
2. Draw the behavioural and structural diagrams as Mermaid, **validated by rendering them with Mermaid CLI** (Section 3).
3. Define the normalised SQLite schema with all constraints (Section 4).
4. Define the REST contract including failure payloads (Section 5).
5. Describe every screen, with design tokens whose contrast ratios were *computed* (Section 6).
6. Cross-check: resolve open Phase 1 items, build the traceability matrix, and verify zero orphan FRs (Section 7).
7. Self-review (closing sections).

### Phase 1 open items resolved in this phase
| Phase 1 open item | Decision (details in the sections noted and `private/decision.md` D8–D13) |
|---|---|
| FR30: may PDF reports embed frames? | **No video frames or thumbnails are ever embedded in the PDF**, whether or not the user opted in. The PDF contains vector charts and 2D skeleton stick-figures drawn from numbers (Section 5, N6; D10). |
| Output comparison video retention policy | Result videos are **skeleton-only by construction** (dark canvas), kept until the user deletes the session. A real-pixel `ghost_on_video` render exists **only** when `retain_video=true` and is deleted with the retained video (Section 5, N5). |
| Rhythm without audio (behaviour) | Rhythm row stored with `available=0`, `score=NULL`, effective weight 0; other four weights renormalised to sum to 1; UI shows "Not available: no music" (Sections 4 and 5). |
| Idle lead-in/lead-out trimming (R6) | Trim low-motion head/tail of the learner clip before DTW; keep trim offsets so timeline times map back to the original video (Section 3.4 and D13). |
| DTW choice (spec says fastdtw) | Exact banded DTW is the default; FastDTW is an optional switch; both are compared by test `UT-DTW-05` before finalising (D13). |
| MediaPipe API | Tasks `PoseLandmarker` in `VIDEO` running mode (D12). |

---

## Planned Repository Folder Tree (preview of the Phase 3 layout)
Nothing below exists yet except `docs/` and `private/`. Phase tags show where each part first appears.

```text
dancecoach-ai/
├── README.md                          # 3A (grows each sub-phase)
├── LICENSE                            # PLACEHOLDER (Shreesh chooses)
├── .gitignore                         # 3A: ignores data/, models/, .env, private/, node_modules/
├── .env.example                       # 3A: all config keys, no secrets
├── docker-compose.yml                 # 3C
├── .github/workflows/ci.yml           # 3C: pytest + frontend build
├── backend/
│   ├── requirements.txt               # 3A: pinned runtime deps
│   ├── requirements-dev.txt           # 3A: pytest, httpx, ruff, etc.
│   ├── pytest.ini
│   ├── app/                           # FastAPI application (web layer)
│   │   ├── main.py                    # 3A: app factory, lifespan (worker start, recovery)
│   │   ├── core/
│   │   │   ├── config.py              # 3A: Settings from .env (limits, thresholds, weights)
│   │   │   ├── logging_setup.py       # 3A: structured logs, never log media or tokens
│   │   │   ├── errors.py              # 3A: AppError + error-code catalogue + handlers
│   │   │   └── security.py            # 3C: password hashing, JWT, signed media tokens
│   │   ├── db/
│   │   │   ├── base.py                # 3A: engine, PRAGMAs (foreign_keys, WAL), Session factory
│   │   │   └── models/                # 3A: SQLAlchemy models (one file per table)
│   │   │       ├── user.py
│   │   │       ├── reference_routine.py
│   │   │       ├── analysis_session.py
│   │   │       ├── metric_score.py
│   │   │       ├── feedback.py
│   │   │       ├── joint_stat.py
│   │   │       └── session_warning.py
│   │   ├── schemas/                   # 3A+: Pydantic request/response models
│   │   ├── repositories/              # 3A+: one repository per aggregate (only layer that runs SQL)
│   │   │   ├── user_repository.py
│   │   │   ├── routine_repository.py
│   │   │   ├── session_repository.py
│   │   │   └── result_repository.py   # metric_scores, feedback, joint_stats, warnings
│   │   ├── services/                  # 3A+: business logic, no HTTP types
│   │   │   ├── auth_service.py        # 3C
│   │   │   ├── analysis_service.py    # 3A: validate, create session, enqueue
│   │   │   ├── routine_service.py     # 3A (read) / 3C (admin upload)
│   │   │   ├── progress_service.py    # 3C
│   │   │   ├── report_service.py      # 3C: PDF (vector, no video frames)
│   │   │   ├── storage_service.py     # 3A: temp/retained/result paths, safe deletion
│   │   │   └── media_token_service.py # 3B: short-lived signed media URLs
│   │   ├── workers/
│   │   │   ├── job_queue.py           # 3A: JobQueue interface + ProcessPool implementation
│   │   │   └── analysis_worker.py     # 3A: runs pipeline, updates progress, ALWAYS cleans up
│   │   └── api/v1/
│   │       ├── deps.py                # current_user, require_admin
│   │       ├── auth.py                # 3C
│   │       ├── meta.py                # 3A/3B
│   │       ├── routines.py            # 3A
│   │       ├── admin_routines.py      # 3C
│   │       ├── analysis.py            # 3A+
│   │       ├── progress.py            # 3C
│   │       └── health.py              # 3A
│   ├── dancecoach/                    # Pure pipeline package (no FastAPI/SQLAlchemy imports)
│   │   ├── config.py                  # 3A: ScoringConfig dataclasses (weights, difficulty thresholds)
│   │   ├── skeleton.py                # 3A: 33-landmark indices, joint-angle definitions, bone list
│   │   ├── validation.py              # 3A: probe + validate video; brightness + detection checks
│   │   ├── pose_extractor.py          # 3A: MediaPipe Tasks PoseLandmarker (VIDEO mode)
│   │   ├── preprocess.py              # 3A: normalise, gap-fill, smooth, resample, trim idle
│   │   ├── aligner.py                 # 3B: banded exact DTW (+ optional FastDTW), lag
│   │   ├── audio.py                   # 3B: librosa beat tracking, velocity peaks
│   │   ├── metrics/
│   │   │   ├── posture.py             # 3A
│   │   │   ├── synchronization.py     # 3B
│   │   │   ├── body_movement.py       # 3B
│   │   │   ├── rhythm.py              # 3B
│   │   │   ├── balance.py             # 3B
│   │   │   └── overall.py             # 3A (angle-only) / 3B (all five)
│   │   ├── feedback/
│   │   │   ├── ranker.py              # 3C: rank worst joints/time windows
│   │   │   ├── templates.py           # 3C: offline rule-based sentences
│   │   │   └── llm_client.py          # 3C: numeric-only payload builder + Claude call + fallback
│   │   ├── visualize/
│   │   │   ├── draw.py                # 3A: skeleton drawing, red/yellow/green colouring
│   │   │   └── renderer.py            # 3A: side-by-side; 3B: ghost overlay; H.264 encode
│   │   └── pipeline.py                # 3A: orchestrates stages, reports progress via callback
│   ├── scripts/
│   │   ├── download_pose_model.py     # 3A: fetches pose_landmarker_*.task once
│   │   ├── seed_demo_data.py          # 3A: demo user (+ admin in 3C)
│   │   ├── build_reference_library.py # 3A (core ingest) / 3C (folder walk + metadata file)
│   │   ├── benchmark.py               # 3B: FPS and seconds-per-minute table
│   │   └── make_synthetic_clips.py    # 3A: darken / time-stretch / mirror helpers for tests
│   └── tests/
│       ├── unit/                      # UT-*
│       ├── integration/               # IT-*
│       ├── sanity/                    # SAN-*
│       ├── robustness/                # ROB-*
│       ├── perf/                      # PERF-*
│       ├── security/                  # SEC-*
│       └── fixtures/                  # tiny self-made clips and synthetic pose arrays
├── frontend/                          # React + Vite + Tailwind + Recharts (JavaScript)
│   ├── package.json  vite.config.js  tailwind.config.js
│   └── src/
│       ├── main.jsx  App.jsx  routes.jsx
│       ├── theme/tokens.css           # design tokens (Section 6)
│       ├── api/client.js              # fetch wrapper, error mapping, polling helper
│       ├── components/                # ScoreGauge, MetricCard, GhostPlayer, Timeline,
│       │                              # BodyHeatmap, CoachingPanel, ProgressChart, ErrorBanner, ...
│       └── pages/                     # Landing, Analyse, Results, Progress, Library, Login, Profile
├── data/                              # runtime data, gitignored (created on first run)
│   ├── db/dancecoach.sqlite3
│   ├── tmp_uploads/<session_id>/      # learner video + music, deleted after analysis
│   ├── retained/<session_id>/         # only when retain_video=true
│   ├── references/<routine_id>/       # reference video/audio + pose.json (+ beats)
│   └── results/<session_id>/          # analysis.json, side_by_side.mp4, ghost_overlay.mp4
├── models/                            # pose_landmarker_*.task (downloaded, gitignored)
├── reference_library_src/             # Shreesh's own licensed clips + metadata.csv (gitignored)
├── docs/
│   ├── phase1-analysis.md
│   ├── phase2-design.md               # this file
│   └── diagrams/                      # rendered .svg and source .mmd for every diagram
└── private/                           # viva prep: NEVER committed (gitignored)
    ├── decision.md
    └── flow.md
```

Layering rule enforced by review and (in 3C) an import-lint test: `api → services → repositories → db`; `services → dancecoach`; **`dancecoach` imports nothing from `app`**. This keeps the pipeline unit-testable without a web server.

---
## 3. Mermaid Diagrams

All diagrams below were **rendered with Mermaid CLI (`mmdc`) during Phase 2 to confirm they parse without errors** (see "How to Review / Verify" for the exact commands); rendered SVGs and the `.mmd` sources are in `docs/diagrams/`. GitHub and Mermaid Live render the same blocks. Notation notes: Mermaid has no native use-case or DFD diagram type, so those two use `flowchart` with shapes and `classDef` styling as the closest valid notation.

### 3.1 System Architecture Diagram
**Explanation.** Five layers: the browser SPA; a thin FastAPI layer that only does HTTP concerns (auth, validation, serialisation); a service layer with business logic; a job layer that runs the pipeline in a **separate worker process** (so the web server stays responsive); and the pure `dancecoach` pipeline package. Data lives in one SQLite file plus four folders on local disk. The **only** outbound network path is the optional Claude call, and it carries numbers only. The MediaPipe model file is downloaded once at setup and is read locally at run time.

```mermaid
flowchart TB
    subgraph CLIENT["1 Presentation layer - browser"]
        SPA["React + Vite SPA<br/>Landing, Analyse, Results, Progress, Library, Login"]
    end

    subgraph APIL["2 API layer - FastAPI"]
        MW["Middleware: CORS, request id, error handler, upload size guard, JWT or demo-guest dependency"]
        RT["Routers v1: auth, meta, routines, admin routines, analysis, progress, health"]
        MW --> RT
    end

    subgraph SVCL["3 Service layer"]
        SV["AuthService, AnalysisService, RoutineService, ProgressService, ReportService, StorageService, MediaTokenService<br/>repositories are the only code that runs SQL"]
    end

    subgraph JOBL["4 Job layer"]
        JQ["JobQueue interface"]
        WK["Worker process - ProcessPool with 1 worker<br/>writes progress to DB, always cleans up in finally"]
        JQ --> WK
    end

    subgraph PIPE["5 Pipeline package dancecoach - no web imports"]
        direction LR
        VAL["validation"] --> POSE["pose_extractor<br/>MediaPipe PoseLandmarker"] --> PRE["preprocess"] --> ALN["aligner<br/>banded DTW"] --> MET["metrics x5<br/>plus overall"] --> FBK["feedback<br/>ranker, templates, llm_client"] --> VIS["visualize<br/>draw, renderer"]
        AUD["audio<br/>librosa beats"] --> MET
    end

    subgraph DATA["Data stores - local disk only"]
        direction LR
        DB[("SQLite<br/>users, routines, sessions, scores, feedback")]
        TMP[("tmp_uploads<br/>deleted after analysis")]
        REFS[("references<br/>media, pose.json, beats")]
        RES[("results<br/>analysis.json, skeleton-only videos")]
        RET[("retained<br/>opt-in only")]
        MODEL[["models<br/>pose_landmarker .task, read-only"]]
    end

    EXT(["Claude API - optional<br/>numeric metrics and template text only<br/>never video or frames"])

    SPA -->|"JSON, multipart upload, Range video"| APIL
    APIL --> SVCL
    SVCL -->|"enqueue session id"| JOBL
    WK --> PIPE
    SVCL --> DB
    SVCL --> RES
    WK --> DB
    PIPE --> TMP
    PIPE --> REFS
    PIPE --> RES
    PIPE --> MODEL
    WK --> RET
    FBK -.->|"optional, numbers only"| EXT
    EXT -.->|"structured JSON reply"| FBK
```

### 3.2 Use Case Diagram
**Explanation.** Learner is the primary actor. Admin is also a learner (generalisation shown by the dotted arrow) with extra library-management cases. The external LLM API is a *secondary* actor that participates only in the optional "rewrite feedback" case, which *extends* the always-present rule-based feedback.

```mermaid
flowchart LR
    LRN[["Learner"]]
    ADM[["Admin"]]
    LLM[["External LLM API - Claude, optional"]]

    subgraph SYS["DanceCoach AI system boundary"]
        UC1(["Register, log in, or continue as guest"])
        UC2(["Browse reference library"])
        UC3(["Submit video for analysis"])
        UC3a(["Validate upload"])
        UC4(["Track analysis progress"])
        UC5(["View results dashboard"])
        UC6(["Review problem moments, slow-motion loop"])
        UC7(["Download PDF report"])
        UC8(["View progress and history"])
        UC9(["Delete my sessions and data"])
        UC10(["Manage profile and privacy options"])
        UC11(["Generate rule-based feedback"])
        UC12(["Rewrite feedback in coaching tone"])
        UC13(["Delete uploaded video after analysis"])
        UC14(["Upload reference routine"])
        UC15(["Edit or deactivate reference routine"])
        UC16(["Build library from folder - CLI script"])
    end

    LRN --- UC1
    LRN --- UC2
    LRN --- UC3
    LRN --- UC4
    LRN --- UC5
    LRN --- UC6
    LRN --- UC7
    LRN --- UC8
    LRN --- UC9
    LRN --- UC10
    ADM -.->|"is also a"| LRN
    ADM --- UC14
    ADM --- UC15
    ADM --- UC16
    UC3 -.->|"include"| UC3a
    UC3 -.->|"include"| UC11
    UC3 -.->|"include"| UC13
    UC12 -.->|"extend"| UC11
    UC12 --- LLM
    UC5 -.->|"include"| UC6

    classDef actor fill:#2b2166,stroke:#ff5ca8,color:#ffffff
    classDef uc fill:#141b3d,stroke:#2dd4bf,color:#e8eaf6
    class LRN,ADM,LLM actor
    class UC1,UC2,UC3,UC3a,UC4,UC5,UC6,UC7,UC8,UC9,UC10,UC11,UC12,UC13,UC14,UC15,UC16 uc
```

### 3.3 Data Flow Diagrams

#### 3.3.1 DFD Level 0 (Context Diagram)
**Explanation.** The whole system is one process. Three external entities exchange data with it. Note what is *absent*: no flow carries video or frames to the LLM API.

```mermaid
flowchart LR
    LRN[/"Learner"/]
    ADM[/"Admin"/]
    LLM[/"External LLM API - optional"/]
    SYS(("0<br/>DanceCoach AI<br/>system"))

    LRN -->|"learner video, optional music, routine choice, difficulty, retain flag, credentials, delete requests"| SYS
    SYS -->|"scores, feedback, result videos, PDF report, progress data, error messages"| LRN
    ADM -->|"reference video, reference audio, style, BPM, difficulty"| SYS
    SYS -->|"library list, ingest status"| ADM
    SYS -->|"numeric metrics and derived text only"| LLM
    LLM -->|"rewritten coaching text as JSON"| SYS
```

#### 3.3.2 DFD Level 1 (Detailed, with data stores)
**Explanation.** Nine processes and six data stores. **D3 Temp upload store** is written by 3.0 and emptied by 8.0 (deletion on every path). **D6 Retained videos** is only written when the opt-in flag is true. Process 6.0 is the only one talking to the external entity, and only with numbers.

```mermaid
flowchart TB
    LRN[/"Learner"/]
    ADM[/"Admin"/]
    LLM[/"External LLM API - optional"/]

    P1("1.0 Authenticate and manage profile")
    P2("2.0 Manage reference library and ingest")
    P3("3.0 Validate upload and queue job")
    P4("4.0 Extract and preprocess pose")
    P5("5.0 Align and score")
    P6("6.0 Generate feedback")
    P7("7.0 Render videos and PDF")
    P8("8.0 Clean up and apply retention")
    P9("9.0 Progress, history and deletion")

    D1[("D1 Users")]
    D2[("D2 Reference library: rows, media, pose.json, beats")]
    D3[("D3 Temp upload store")]
    D4[("D4 Sessions, scores, feedback, warnings")]
    D5[("D5 Results store: analysis.json, skeleton videos")]
    D6[("D6 Retained videos - opt-in only")]

    LRN -->|"credentials, profile edits"| P1
    P1 -->|"JWT, profile"| LRN
    P1 <-->|"user rows"| D1

    ADM -->|"reference media and metadata"| P2
    P2 -->|"ingest status"| ADM
    P2 -->|"routine rows, media, pose.json, beats"| D2
    D2 -->|"routine list and previews"| LRN

    LRN -->|"video, music, routine id, difficulty, retain flag"| P3
    D2 -->|"routine metadata"| P3
    P3 -->|"raw upload"| D3
    P3 -->|"session row status queued"| D4
    P3 -->|"early errors: format, size, length"| LRN

    D3 -->|"learner video"| P4
    D2 -->|"reference pose"| P4
    P4 -->|"normalised pose sequences"| P5
    P4 -->|"learner pose.json"| D5
    P4 -->|"stage and progress updates"| D4

    D2 -->|"reference beats"| P5
    P5 -->|"warping path, lag, per-joint deviations"| D5
    P5 -->|"metric_scores, joint_stats, warnings"| D4
    P5 -->|"scores and ranked deviations"| P6

    P6 -->|"numbers and template text"| LLM
    LLM -->|"coaching text JSON"| P6
    P6 -->|"feedback rows"| D4

    D5 -->|"pose, path, deviations"| P7
    D6 -->|"retained frames, only if opted in"| P7
    P7 -->|"skeleton-only videos"| D5
    P7 -->|"results, signed media URLs, PDF"| LRN

    P3 -->|"job id"| P8
    P8 -->|"delete upload on success or failure"| D3
    P8 -->|"move upload if retain flag"| D6
    P8 -->|"final status done or failed with error code"| D4
    D4 -->|"failure message and hint"| LRN

    LRN -->|"history, chart and delete requests"| P9
    D4 -->|"sessions and scores"| P9
    P9 -->|"charts, streak, history"| LRN
    P9 -->|"delete sessions"| D4
    P9 -->|"delete files"| D5
    P9 -->|"delete files"| D6
```

### 3.4 Sequence Diagram: one complete analysis session
**Explanation.** Covers the happy path plus the main failure branches: synchronous rejection (format, size, length, unknown routine), asynchronous failure (no person, low light), and the optional LLM step falling back to templates. Key design points visible here: the POST returns `202` immediately; **polling reads only the database**, never the worker; **deletion of the upload happens in the worker's `finally` step**, so it also runs after failures; media is fetched later through short-lived signed URLs because a browser `<video>` element cannot send an `Authorization` header.

```mermaid
sequenceDiagram
    autonumber
    actor U as Learner
    participant FE as React SPA
    participant API as FastAPI router
    participant SVC as AnalysisService
    participant FS as File store
    participant DB as SQLite
    participant Q as JobQueue
    participant W as Worker process
    participant PL as Pipeline modules
    participant LLM as Claude API optional

    U->>FE: choose routine, difficulty, music, file, tick consent
    FE->>API: POST /api/v1/analysis multipart with Bearer token
    API->>API: verify JWT, reject if more than 1 active job
    API->>FS: stream upload to tmp_uploads/SID/ with running size check
    API->>SVC: create_session(user, routine, options, file info)
    SVC->>SVC: probe container, duration, decodable frames
    alt invalid input
        SVC-->>API: AppError FILE_TOO_LARGE, UNSUPPORTED_FORMAT, VIDEO_TOO_SHORT or ROUTINE_NOT_FOUND
        API->>FS: delete tmp_uploads/SID/
        API-->>FE: 4xx JSON error with code, message, hint
        FE-->>U: show clear error banner
    else valid input
        SVC->>DB: INSERT analysis_session status queued
        SVC->>Q: enqueue(session_id)
        API-->>FE: 202 session_id, status_url
        FE-->>U: show processing screen
    end

    par Frontend polling
        loop every 1 to 2 seconds until done or failed
            FE->>API: GET /analysis/SID/status
            API->>DB: SELECT status, stage, progress, error
            API-->>FE: 200 status, stage, progress_pct
        end
    and Background job
        Q->>W: run(session_id)
        W->>DB: status processing, stage validating
        W->>PL: brightness check and detection check on sampled frames
        alt no person or too dark
            W->>DB: status failed, error_code NO_PERSON_DETECTED or LOW_LIGHT
        else video usable
            W->>PL: pose extraction on every frame, local only
            W->>DB: stage pose_extraction with progress
            W->>PL: preprocess, align with DTW, compute metrics
            W->>DB: stage alignment, stage metrics
            W->>PL: rank deviations, build template feedback
            opt LLM enabled and API key present
                W->>LLM: JSON of metrics and template text only
                alt reply valid
                    LLM-->>W: structured coaching text
                else timeout or invalid reply
                    LLM-->>W: error
                    W->>W: keep template text
                end
            end
            W->>PL: render skeleton videos, plus ghost_on_video if retain flag
            W->>DB: INSERT metric_scores, feedback, joint_stats, warnings
            W->>DB: status done, progress 100
        end
        W->>FS: finally delete tmp_uploads/SID/, or move to retained/ if opted in and done
        W->>DB: set video_deleted_at when the upload was deleted
    end

    FE->>API: GET /analysis/SID/results
    API->>DB: read scores, feedback, joints, warnings
    API-->>FE: 200 results JSON with signed media URLs
    FE->>API: GET /analysis/SID/media/ghost_overlay?st=token with Range header
    API-->>FE: 206 partial video
    FE->>API: GET /analysis/SID/report.pdf with Bearer token
    API-->>FE: 200 PDF, vector charts only, no video frames
    FE-->>U: dashboard, timeline, PDF download
```

### 3.5 Class Diagrams
Split into three diagrams (pipeline / web layers / persistence) because a single diagram of this size is unreadable. Together they cover: core pipeline modules, FastAPI service and repository layer, SQLAlchemy models.

#### 3.5.1 Core pipeline modules (`dancecoach/`)
**Explanation.** `AnalysisPipeline` orchestrates stateless stage classes passing immutable data objects (`PoseSequence`, `AlignmentResult`, `MetricResult`). Every metric implements the same `Metric` interface, which is what makes the "each metric has tests and documented formula" rule easy to satisfy. `Aligner` is an interface with two implementations to allow the exact-versus-FastDTW comparison.

```mermaid
classDiagram
    direction LR
    class AnalysisPipeline {
        +run(job, on_progress) PipelineResult
        -cleanup_hooks
    }
    class VideoValidator {
        +probe(path) VideoInfo
        +check_limits(info) None
        +check_brightness(path) float
        +check_detection(path) float
    }
    class PoseExtractor {
        +extract(path, on_progress) PoseSequence
        -build_landmarker() PoseLandmarker
    }
    class PoseSequence {
        +landmarks ndarray T x 33 x 4
        +timestamps_ms ndarray
        +detected ndarray bool
        +fps float
        +world_landmarks optional
    }
    class Preprocessor {
        +normalise(seq) PoseSequence
        +fill_gaps(seq) PoseSequence
        +smooth(seq) PoseSequence
        +resample(seq, fps) PoseSequence
        +trim_idle(seq) TrimResult
        +mirror_lr(seq) PoseSequence
    }
    class Aligner {
        <<interface>>
        +align(learner, reference) AlignmentResult
    }
    class BandedExactDTW {
        +band_ratio float
        +align(learner, reference) AlignmentResult
    }
    class FastDTWAligner {
        +radius int
        +align(learner, reference) AlignmentResult
    }
    class AlignmentResult {
        +path ndarray N x 2
        +distance_norm float
        +lag_ms ndarray
        +band_hit_ratio float
    }
    class BeatTracker {
        +beats(audio_path) BeatInfo
        +velocity_peaks(seq) ndarray
    }
    class Metric {
        <<abstract>>
        +key str
        +compute(ctx, cfg) MetricResult
    }
    class PostureMetric
    class SynchronizationMetric
    class BodyMovementMetric
    class RhythmMetric
    class BalanceMetric
    class MetricResult {
        +key str
        +score float 0 to 100
        +available bool
        +detail dict
    }
    class OverallScorer {
        +combine(results, weights) float
        +renormalise(weights, unavailable) dict
    }
    class FeedbackRanker {
        +rank(ctx, results) list
    }
    class TemplateFeedback {
        +render(item) str
    }
    class LlmClient {
        +enabled bool
        +build_payload(items, scores) dict
        +rewrite(payload) dict
    }
    class FeedbackItem {
        +rank int
        +metric str
        +joint str
        +start_ms int
        +end_ms int
        +deviation float
        +severity str
    }
    class Renderer {
        +side_by_side(ctx, out) Path
        +ghost_overlay(ctx, out, background) Path
        +encode_h264(frames, out) Path
    }

    AnalysisPipeline --> VideoValidator
    AnalysisPipeline --> PoseExtractor
    AnalysisPipeline --> Preprocessor
    AnalysisPipeline --> Aligner
    AnalysisPipeline --> BeatTracker
    AnalysisPipeline --> Metric
    AnalysisPipeline --> OverallScorer
    AnalysisPipeline --> FeedbackRanker
    AnalysisPipeline --> LlmClient
    AnalysisPipeline --> Renderer
    PoseExtractor ..> PoseSequence : creates
    Preprocessor ..> PoseSequence : transforms
    Aligner <|.. BandedExactDTW
    Aligner <|.. FastDTWAligner
    Aligner ..> AlignmentResult : creates
    Metric <|-- PostureMetric
    Metric <|-- SynchronizationMetric
    Metric <|-- BodyMovementMetric
    Metric <|-- RhythmMetric
    Metric <|-- BalanceMetric
    Metric ..> MetricResult : returns
    FeedbackRanker ..> FeedbackItem : creates
    TemplateFeedback ..> FeedbackItem : renders
    LlmClient ..> FeedbackItem : rewrites text of
    FeedbackRanker --> TemplateFeedback
```

#### 3.5.2 FastAPI web, service and repository layers (`app/`)
**Explanation.** Routers only translate HTTP to service calls. Services own business rules (limits, ownership checks, privacy rules) and never import FastAPI types. Repositories are the only classes that run queries. `JobQueue` is an interface so the `ProcessPool` implementation could later be swapped for Celery/RQ without touching services.

```mermaid
classDiagram
    direction LR
    class AuthRouter
    class RoutinesRouter
    class AdminRoutinesRouter
    class AnalysisRouter
    class ProgressRouter
    class MetaRouter
    class HealthRouter

    class AuthService {
        +register(email, password, name) User
        +login(email, password) Token
        +guest() Token
        +delete_account(user) None
    }
    class AnalysisService {
        +submit(user, form, upload) SessionRef
        +status(user, session_id) StatusView
        +results(user, session_id) ResultsView
        +delete_session(user, session_id) None
        +delete_video(user, session_id) None
    }
    class RoutineService {
        +list(filters) list
        +get(routine_id) Routine
        +ingest(admin, form, files) Routine
        +deactivate(admin, routine_id) None
    }
    class ProgressService {
        +summary(user) Summary
        +timeseries(user, metric, range) list
        +streak(user) int
        +delete_history(user) None
    }
    class ReportService {
        +build_pdf(user, session_id) bytes
    }
    class StorageService {
        +session_tmp_dir(sid) Path
        +safe_join(base, name) Path
        +delete_tree(path) None
        +move_to_retained(sid) Path
    }
    class MediaTokenService {
        +sign(session_id, kind) str
        +verify(token) Claims
    }
    class JobQueue {
        <<interface>>
        +enqueue(kind, entity_id) None
        +recover_on_startup() None
    }
    class ProcessPoolJobQueue
    class AnalysisWorker {
        +run(session_id) None
    }

    class UserRepository
    class RoutineRepository
    class SessionRepository {
        +create(session) AnalysisSession
        +set_status(sid, status, stage, pct) None
        +list_for_user(uid, page) list
        +active_count(uid) int
    }
    class ResultRepository {
        +save_results(sid, scores, feedback, joints, warnings) None
        +load_results(sid) ResultBundle
    }

    AuthRouter --> AuthService
    RoutinesRouter --> RoutineService
    AdminRoutinesRouter --> RoutineService
    AnalysisRouter --> AnalysisService
    AnalysisRouter --> ReportService
    AnalysisRouter --> MediaTokenService
    ProgressRouter --> ProgressService
    AnalysisService --> JobQueue
    AnalysisService --> StorageService
    AnalysisService --> SessionRepository
    AnalysisService --> RoutineRepository
    AnalysisService --> ResultRepository
    AuthService --> UserRepository
    RoutineService --> RoutineRepository
    ProgressService --> SessionRepository
    ProgressService --> ResultRepository
    ReportService --> ResultRepository
    JobQueue <|.. ProcessPoolJobQueue
    ProcessPoolJobQueue --> AnalysisWorker
    AnalysisWorker --> SessionRepository
    AnalysisWorker --> ResultRepository
    AnalysisWorker --> StorageService
```

#### 3.5.3 SQLAlchemy models (`app/db/models/`)
**Explanation.** One model class per table (Section 4). `AnalysisSession` is the aggregate root: deleting it cascades to scores, feedback, joint stats and warnings. `ReferenceRoutine` is protected from deletion while sessions reference it.

```mermaid
classDiagram
    direction LR
    class User {
        +int id
        +str email
        +str display_name
        +str password_hash
        +str role
        +bool is_guest
        +str timezone
        +str preferred_difficulty
        +bool default_retain_video
        +datetime created_at
    }
    class ReferenceRoutine {
        +int id
        +str slug
        +str title
        +str style
        +float bpm
        +str difficulty
        +float duration_s
        +str ingest_status
        +bool has_video
        +bool has_audio
        +str source
        +int created_by
    }
    class AnalysisSession {
        +str id
        +int user_id
        +int routine_id
        +str difficulty
        +str music_source
        +bool retain_video
        +bool mirror
        +str status
        +str stage
        +int progress_pct
        +str error_code
        +str llm_status
        +datetime video_deleted_at
        +datetime created_at
        +datetime finished_at
    }
    class MetricScore {
        +int id
        +str session_id
        +str metric
        +float score
        +float weight
        +bool available
        +dict detail_json
    }
    class Feedback {
        +int id
        +str session_id
        +int rank
        +str kind
        +str metric
        +str joint
        +int start_ms
        +int end_ms
        +float deviation
        +str severity
        +str text_template
        +str text_coaching
    }
    class JointStat {
        +str session_id
        +str joint
        +float mean_dev
        +float max_dev
        +float pct_yellow
        +float pct_red
    }
    class SessionWarning {
        +int id
        +str session_id
        +str code
        +dict detail_json
    }
    User "1" --> "0..*" AnalysisSession : owns
    ReferenceRoutine "1" --> "0..*" AnalysisSession : compared against
    User "0..1" --> "0..*" ReferenceRoutine : uploads
    AnalysisSession "1" *-- "0..*" MetricScore
    AnalysisSession "1" *-- "0..*" Feedback
    AnalysisSession "1" *-- "0..*" JointStat
    AnalysisSession "1" *-- "0..*" SessionWarning
```

### 3.6 ER Diagram
**Explanation.** The five entities required by the specification (`User`, `ReferenceRoutine`, `Session` → table `analysis_sessions`, `MetricScore`, `Feedback`) plus two small child tables added to keep the schema in 3NF: `JOINT_STAT` (per-joint summary for the heatmap and progress) and `SESSION_WARNING` (a repeating group, so it cannot be a column). **Job status lives on `ANALYSIS_SESSION`** (`status`, `stage`, `progress_pct`, `error_code`) rather than a separate `AnalysisJob` table because it is strictly one-to-one with the session; see D8. The overall score is stored as a `METRIC_SCORE` row with `metric = 'overall'` so no derived column is duplicated. The table is named `analysis_sessions` to avoid confusion with login sessions.

```mermaid
erDiagram
    USER ||--o{ ANALYSIS_SESSION : "owns"
    USER |o--o{ REFERENCE_ROUTINE : "uploads as admin"
    REFERENCE_ROUTINE ||--o{ ANALYSIS_SESSION : "is compared against"
    ANALYSIS_SESSION ||--o{ METRIC_SCORE : "has"
    ANALYSIS_SESSION ||--o{ FEEDBACK : "has"
    ANALYSIS_SESSION ||--o{ JOINT_STAT : "has"
    ANALYSIS_SESSION ||--o{ SESSION_WARNING : "has"

    USER {
        integer id PK
        text email UK "lower-case, NULL for guests"
        text display_name
        text password_hash "NULL for guests"
        text role "learner or admin"
        integer is_guest "0 or 1"
        text timezone "IANA name, for streaks"
        text preferred_difficulty
        integer default_retain_video
        text created_at
    }
    REFERENCE_ROUTINE {
        integer id PK
        text slug UK
        text title
        text style
        real bpm "NULL if unknown"
        text difficulty
        real duration_s "NULL until ingest is ready"
        integer has_video
        integer has_audio
        text ingest_status "processing, ready, failed"
        text ingest_error_code
        text source
        text attribution
        integer is_active
        integer created_by FK "NULL allowed"
        text created_at
    }
    ANALYSIS_SESSION {
        text id PK "UUID4 string"
        integer user_id FK
        integer routine_id FK
        text difficulty
        text music_source "reference, upload, none"
        integer retain_video
        integer mirror
        text status "queued, processing, done, failed"
        text stage
        integer progress_pct
        text error_code "NULL unless failed"
        text error_detail "JSON"
        text llm_status
        text scoring_version
        real video_duration_s
        integer video_size_bytes
        text video_deleted_at "privacy audit timestamp"
        text created_at
        text finished_at
    }
    METRIC_SCORE {
        integer id PK
        text session_id FK
        text metric "posture, synchronization, body_movement, rhythm, balance, overall"
        real score "0 to 100, NULL if unavailable"
        real weight "effective weight, NULL for overall"
        integer available
        text reason_code
        text detail_json
    }
    FEEDBACK {
        integer id PK
        text session_id FK
        integer rank
        text kind "summary, issue, strength"
        text metric
        text joint
        integer start_ms
        integer end_ms
        integer ref_start_ms
        real deviation
        text unit
        text severity "good, minor, major"
        text text_template
        text text_coaching "LLM rewrite, NULL if none"
    }
    JOINT_STAT {
        text session_id PK, FK
        text joint PK
        real mean_dev
        real max_dev
        real pct_yellow
        real pct_red
    }
    SESSION_WARNING {
        integer id PK
        text session_id FK
        text code
        text detail_json
    }
```

### 3.7 Job Lifecycle (state diagram)
**Explanation.** Complements the sequence diagram. A job only moves forward; there is no cancel in v1 (deleting a processing session returns `409 SESSION_BUSY`). On server restart, `queued` jobs are re-enqueued and `processing` jobs are marked `failed` with `SERVER_RESTARTED` (and their temp upload deleted), so nothing is ever stuck.

```mermaid
stateDiagram-v2
    [*] --> queued: POST /analysis accepted
    queued --> processing: worker picks job
    queued --> failed: upload file missing at recovery
    state processing {
        [*] --> validating
        validating --> pose_extraction
        pose_extraction --> preprocessing
        preprocessing --> alignment
        alignment --> metrics
        metrics --> feedback
        feedback --> rendering
        rendering --> [*]
    }
    processing --> done: results saved
    processing --> failed: NO_PERSON_DETECTED, LOW_LIGHT, PIPELINE_ERROR, SERVER_RESTARTED
    done --> [*]: cleanup runs
    failed --> [*]: cleanup runs
```

---
## 4. Normalised Relational Schema (3NF) for SQLite via SQLAlchemy

### 4.1 Conventions
- **Engine settings (applied on every connection by an SQLAlchemy event):** `PRAGMA foreign_keys = ON; PRAGMA journal_mode = WAL; PRAGMA busy_timeout = 5000;`. WAL lets the API read progress while the worker process writes.
- **Types:** SQLite uses type affinity, so `INTEGER`, `REAL`, `TEXT` only. Booleans are `INTEGER` with `CHECK (x IN (0,1))`. Timestamps are UTC text written by SQLAlchemy `DateTime` (`YYYY-MM-DD HH:MM:SS.ffffff`); the API serialises them as ISO-8601 with `Z`. JSON columns are `TEXT` guarded by `CHECK (json_valid(col))` (needs SQLite JSON1, which is built into current SQLite; availability in the Windows Python build is `VERIFY` in 3A).
- **Primary keys:** surrogate `INTEGER PRIMARY KEY` (rowid alias) except `analysis_sessions.id`, a UUID4 string, because session ids appear in URLs and must not be guessable or enumerable.
- **Files are not columns.** Paths such as the learner upload, `analysis.json` and result videos are **derived from ids by convention** (`data/results/{session_id}/analysis.json`) in `StorageService`, so no path is stored twice and no user-supplied string ever becomes a path (NFR11).
- **Allowed value sets** below are enforced twice: by `CHECK` in the database and by Pydantic enums in the API.
- All enumerations are in lower snake case, except error and warning codes which are UPPER_SNAKE_CASE.

### 4.2 DDL

```sql
-- 1. users --------------------------------------------------------------
CREATE TABLE users (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    email                 TEXT,
    display_name          TEXT    NOT NULL,
    password_hash         TEXT,
    role                  TEXT    NOT NULL DEFAULT 'learner',
    is_guest              INTEGER NOT NULL DEFAULT 0,
    timezone              TEXT    NOT NULL DEFAULT 'UTC',
    preferred_difficulty  TEXT    NOT NULL DEFAULT 'intermediate',
    default_retain_video  INTEGER NOT NULL DEFAULT 0,
    created_at            TEXT    NOT NULL DEFAULT (datetime('now')),
    CONSTRAINT uq_users_email UNIQUE (email),
    CONSTRAINT ck_users_role CHECK (role IN ('learner', 'admin')),
    CONSTRAINT ck_users_guest_flag CHECK (is_guest IN (0, 1)),
    CONSTRAINT ck_users_difficulty CHECK (preferred_difficulty IN ('beginner', 'intermediate', 'pro')),
    CONSTRAINT ck_users_retain_flag CHECK (default_retain_video IN (0, 1)),
    CONSTRAINT ck_users_email_lower CHECK (email IS NULL OR email = lower(email)),
    CONSTRAINT ck_users_name_len CHECK (length(display_name) BETWEEN 1 AND 60),
    -- a guest has no email and no password; a registered user has both; guests are never admins
    CONSTRAINT ck_users_guest_shape CHECK (
        (is_guest = 1 AND email IS NULL AND password_hash IS NULL AND role = 'learner')
        OR
        (is_guest = 0 AND email IS NOT NULL AND password_hash IS NOT NULL)
    )
);

-- 2. reference_routines ------------------------------------------------
CREATE TABLE reference_routines (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    slug               TEXT    NOT NULL,
    title              TEXT    NOT NULL,
    style              TEXT    NOT NULL,
    bpm                REAL,
    difficulty         TEXT    NOT NULL,
    duration_s         REAL,
    has_video          INTEGER NOT NULL DEFAULT 0,
    has_audio          INTEGER NOT NULL DEFAULT 0,
    ingest_status      TEXT    NOT NULL DEFAULT 'processing',
    ingest_error_code  TEXT,
    source             TEXT    NOT NULL DEFAULT 'self_recorded',
    attribution        TEXT,
    is_active          INTEGER NOT NULL DEFAULT 1,
    created_by         INTEGER,
    created_at         TEXT    NOT NULL DEFAULT (datetime('now')),
    CONSTRAINT uq_routines_slug UNIQUE (slug),
    CONSTRAINT ck_routines_slug CHECK (slug GLOB '[a-z0-9]*' AND slug NOT GLOB '*[^a-z0-9-]*' AND length(slug) BETWEEN 1 AND 64),
    CONSTRAINT ck_routines_title_len CHECK (length(title) BETWEEN 1 AND 120),
    CONSTRAINT ck_routines_style_len CHECK (length(style) BETWEEN 1 AND 40),
    CONSTRAINT ck_routines_bpm CHECK (bpm IS NULL OR bpm BETWEEN 40 AND 240),
    CONSTRAINT ck_routines_difficulty CHECK (difficulty IN ('beginner', 'intermediate', 'pro')),
    CONSTRAINT ck_routines_duration CHECK (duration_s IS NULL OR duration_s > 0),
    CONSTRAINT ck_routines_flags CHECK (has_video IN (0, 1) AND has_audio IN (0, 1) AND is_active IN (0, 1)),
    CONSTRAINT ck_routines_ingest_status CHECK (ingest_status IN ('processing', 'ready', 'failed')),
    CONSTRAINT ck_routines_ready_has_duration CHECK (ingest_status <> 'ready' OR duration_s IS NOT NULL),
    CONSTRAINT ck_routines_failed_has_code CHECK ((ingest_status = 'failed') = (ingest_error_code IS NOT NULL)),
    CONSTRAINT ck_routines_source CHECK (source IN ('self_recorded', 'licensed', 'aist_plus_plus', 'finedance', 'other')),
    -- NFR15: dataset-derived routines must carry an attribution string
    CONSTRAINT ck_routines_attribution CHECK (source NOT IN ('aist_plus_plus', 'finedance') OR attribution IS NOT NULL),
    CONSTRAINT fk_routines_created_by FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL
);
CREATE INDEX ix_routines_browse ON reference_routines (is_active, ingest_status, style, difficulty);

-- 3. analysis_sessions (spec name: Session; also holds job status) -------
CREATE TABLE analysis_sessions (
    id                 TEXT    PRIMARY KEY,                   -- UUID4 string, 36 chars
    user_id            INTEGER NOT NULL,
    routine_id         INTEGER NOT NULL,
    difficulty         TEXT    NOT NULL,
    music_source       TEXT    NOT NULL DEFAULT 'none',
    retain_video       INTEGER NOT NULL DEFAULT 0,
    mirror             INTEGER NOT NULL DEFAULT 0,
    status             TEXT    NOT NULL DEFAULT 'queued',
    stage              TEXT    NOT NULL DEFAULT 'queued',
    progress_pct       INTEGER NOT NULL DEFAULT 0,
    error_code         TEXT,
    error_detail       TEXT,                                  -- JSON: facts about THIS failure, e.g. measured duration
    llm_status         TEXT    NOT NULL DEFAULT 'disabled',
    scoring_version    TEXT    NOT NULL,
    video_duration_s   REAL,
    video_size_bytes   INTEGER,
    video_deleted_at   TEXT,
    created_at         TEXT    NOT NULL DEFAULT (datetime('now')),
    started_at         TEXT,
    finished_at        TEXT,
    CONSTRAINT ck_sessions_id_len CHECK (length(id) = 36),
    CONSTRAINT ck_sessions_difficulty CHECK (difficulty IN ('beginner', 'intermediate', 'pro')),
    CONSTRAINT ck_sessions_music CHECK (music_source IN ('reference', 'upload', 'none')),
    CONSTRAINT ck_sessions_flags CHECK (retain_video IN (0, 1) AND mirror IN (0, 1)),
    CONSTRAINT ck_sessions_status CHECK (status IN ('queued', 'processing', 'done', 'failed')),
    CONSTRAINT ck_sessions_stage CHECK (stage IN ('queued', 'validating', 'pose_extraction', 'preprocessing',
                                                  'alignment', 'metrics', 'feedback', 'rendering', 'finished')),
    CONSTRAINT ck_sessions_progress CHECK (progress_pct BETWEEN 0 AND 100),
    CONSTRAINT ck_sessions_done_progress CHECK (status <> 'done' OR (progress_pct = 100 AND stage = 'finished')),
    CONSTRAINT ck_sessions_error_pairing CHECK ((status = 'failed') = (error_code IS NOT NULL)),
    CONSTRAINT ck_sessions_error_code CHECK (error_code IS NULL OR error_code IN
        ('NO_PERSON_DETECTED', 'LOW_LIGHT', 'VIDEO_UNREADABLE', 'REFERENCE_DATA_MISSING', 'PIPELINE_ERROR', 'SERVER_RESTARTED')),
    CONSTRAINT ck_sessions_error_detail CHECK (error_detail IS NULL OR json_valid(error_detail)),
    CONSTRAINT ck_sessions_finished CHECK ((status IN ('done', 'failed')) = (finished_at IS NOT NULL)),
    CONSTRAINT ck_sessions_llm CHECK (llm_status IN ('disabled', 'not_configured', 'ok', 'failed')),
    CONSTRAINT ck_sessions_duration CHECK (video_duration_s IS NULL OR video_duration_s > 0),
    CONSTRAINT ck_sessions_size CHECK (video_size_bytes IS NULL OR video_size_bytes > 0),
    CONSTRAINT fk_sessions_user    FOREIGN KEY (user_id)    REFERENCES users (id)              ON DELETE CASCADE,
    CONSTRAINT fk_sessions_routine FOREIGN KEY (routine_id) REFERENCES reference_routines (id) ON DELETE RESTRICT
);
CREATE INDEX ix_sessions_user_created ON analysis_sessions (user_id, created_at DESC);
CREATE INDEX ix_sessions_user_routine ON analysis_sessions (user_id, routine_id, created_at);
CREATE INDEX ix_sessions_active ON analysis_sessions (status) WHERE status IN ('queued', 'processing');
CREATE INDEX ix_sessions_routine ON analysis_sessions (routine_id);

-- 4. metric_scores -----------------------------------------------------
CREATE TABLE metric_scores (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   TEXT    NOT NULL,
    metric       TEXT    NOT NULL,
    score        REAL,
    weight       REAL,
    available    INTEGER NOT NULL DEFAULT 1,
    reason_code  TEXT,
    detail_json  TEXT,
    CONSTRAINT uq_metric_per_session UNIQUE (session_id, metric),
    CONSTRAINT ck_metric_name CHECK (metric IN ('posture', 'synchronization', 'body_movement', 'rhythm', 'balance', 'overall')),
    CONSTRAINT ck_metric_score CHECK (score IS NULL OR score BETWEEN 0 AND 100),          -- bounds rule from spec
    CONSTRAINT ck_metric_weight CHECK (weight IS NULL OR weight BETWEEN 0 AND 1),
    CONSTRAINT ck_metric_available CHECK (available IN (0, 1)),
    CONSTRAINT ck_metric_avail_pairing CHECK ((available = 1) = (score IS NOT NULL)),
    CONSTRAINT ck_metric_reason CHECK ((available = 0) = (reason_code IS NOT NULL)),
    CONSTRAINT ck_metric_reason_code CHECK (reason_code IS NULL OR reason_code IN ('NO_MUSIC', 'MUSIC_UNREADABLE', 'INSUFFICIENT_LANDMARKS')),
    CONSTRAINT ck_metric_weight_shape CHECK (
        (metric = 'overall' AND weight IS NULL) OR (metric <> 'overall' AND weight IS NOT NULL)),
    CONSTRAINT ck_metric_unavailable_weight CHECK (available = 1 OR weight = 0),
    CONSTRAINT ck_metric_overall_available CHECK (metric <> 'overall' OR available = 1),
    CONSTRAINT ck_metric_detail CHECK (detail_json IS NULL OR json_valid(detail_json)),
    CONSTRAINT fk_metric_session FOREIGN KEY (session_id) REFERENCES analysis_sessions (id) ON DELETE CASCADE
);
CREATE INDEX ix_metric_progress ON metric_scores (metric, session_id);

-- 5. feedback ----------------------------------------------------------
CREATE TABLE feedback (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT    NOT NULL,
    rank            INTEGER NOT NULL,
    kind            TEXT    NOT NULL,
    metric          TEXT,
    joint           TEXT,
    start_ms        INTEGER,
    end_ms          INTEGER,
    ref_start_ms    INTEGER,
    deviation       REAL,
    unit            TEXT,
    severity        TEXT,
    text_template   TEXT    NOT NULL,
    text_coaching   TEXT,
    CONSTRAINT uq_feedback_rank UNIQUE (session_id, rank),
    CONSTRAINT ck_feedback_rank CHECK (rank >= 0),
    CONSTRAINT ck_feedback_kind CHECK (kind IN ('summary', 'issue', 'strength')),
    CONSTRAINT ck_feedback_metric CHECK (metric IS NULL OR metric IN ('posture', 'synchronization', 'body_movement', 'rhythm', 'balance')),
    CONSTRAINT ck_feedback_joint CHECK (joint IS NULL OR joint IN
        ('spine', 'left_shoulder', 'right_shoulder', 'left_elbow', 'right_elbow', 'left_hip', 'right_hip',
         'left_knee', 'right_knee', 'left_ankle', 'right_ankle')),
    CONSTRAINT ck_feedback_times CHECK (
        (start_ms IS NULL) = (end_ms IS NULL) AND (start_ms IS NULL OR (start_ms >= 0 AND end_ms >= start_ms))),
    CONSTRAINT ck_feedback_ref_time CHECK (ref_start_ms IS NULL OR ref_start_ms >= 0),
    CONSTRAINT ck_feedback_unit CHECK (unit IS NULL OR unit IN ('deg', 'torso_len', 'ms', 'score')),
    CONSTRAINT ck_feedback_dev_unit CHECK ((deviation IS NULL) = (unit IS NULL)),
    CONSTRAINT ck_feedback_severity CHECK (
        (kind = 'summary' AND severity IS NULL) OR
        (kind = 'issue' AND severity IN ('minor', 'major')) OR
        (kind = 'strength' AND severity = 'good')),
    CONSTRAINT ck_feedback_summary_shape CHECK (
        kind <> 'summary' OR (rank = 0 AND metric IS NULL AND joint IS NULL AND start_ms IS NULL)),
    CONSTRAINT ck_feedback_nonsummary_metric CHECK (kind = 'summary' OR metric IS NOT NULL),
    CONSTRAINT ck_feedback_text_len CHECK (length(text_template) <= 600 AND (text_coaching IS NULL OR length(text_coaching) <= 600)),
    CONSTRAINT fk_feedback_session FOREIGN KEY (session_id) REFERENCES analysis_sessions (id) ON DELETE CASCADE
);
CREATE INDEX ix_feedback_timeline ON feedback (session_id, start_ms);

-- 6. joint_stats (per-joint summary for heatmap and progress) ----------
CREATE TABLE joint_stats (
    session_id   TEXT NOT NULL,
    joint        TEXT NOT NULL,
    mean_dev     REAL NOT NULL,                              -- mean absolute angle deviation, degrees
    max_dev      REAL NOT NULL,
    pct_yellow   REAL NOT NULL,                              -- fraction of aligned frames in yellow band
    pct_red      REAL NOT NULL,                              -- fraction of aligned frames in red band
    CONSTRAINT pk_joint_stats PRIMARY KEY (session_id, joint),
    CONSTRAINT ck_joint_name CHECK (joint IN
        ('spine', 'left_shoulder', 'right_shoulder', 'left_elbow', 'right_elbow', 'left_hip', 'right_hip',
         'left_knee', 'right_knee', 'left_ankle', 'right_ankle')),
    CONSTRAINT ck_joint_dev CHECK (mean_dev >= 0 AND max_dev >= mean_dev),
    CONSTRAINT ck_joint_pct CHECK (pct_yellow BETWEEN 0 AND 1 AND pct_red BETWEEN 0 AND 1 AND pct_yellow + pct_red <= 1.000001),
    CONSTRAINT fk_joint_session FOREIGN KEY (session_id) REFERENCES analysis_sessions (id) ON DELETE CASCADE
) WITHOUT ROWID;
CREATE INDEX ix_joint_progress ON joint_stats (joint, session_id);

-- 7. session_warnings (repeating group, kept out of the session row) ----
CREATE TABLE session_warnings (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   TEXT NOT NULL,
    code         TEXT NOT NULL,
    detail_json  TEXT,
    CONSTRAINT uq_warning_per_session UNIQUE (session_id, code),
    CONSTRAINT ck_warning_code CHECK (code IN
        ('LOW_LIGHT', 'LOW_DETECTION_RATE', 'BODY_ROTATED', 'MIRRORED_SUSPECTED', 'MULTIPLE_PEOPLE',
         'LENGTH_RATIO_EXTREME', 'PARTIAL_BODY', 'MUSIC_UNREADABLE', 'TEMPO_MISMATCH', 'LLM_FALLBACK_USED')),
    CONSTRAINT ck_warning_detail CHECK (detail_json IS NULL OR json_valid(detail_json)),
    CONSTRAINT fk_warning_session FOREIGN KEY (session_id) REFERENCES analysis_sessions (id) ON DELETE CASCADE
);
```

Two things in the DDL worth noting for review: (1) the rule that `music_source = 'reference'` requires the routine to have audio is a cross-table rule so it is enforced in `AnalysisService` (error `MUSIC_SOURCE_UNAVAILABLE`), not in a `CHECK`; (2) `ck_metric_overall_available`: the overall score always exists because it is renormalised over the available metrics.

### 4.3 Table summary
| # | Table | Purpose | PK | Foreign keys (ON DELETE) | UNIQUE | Main indexes |
|---|---|---|---|---|---|---|
| 1 | `users` | Accounts, guests, admin role, per-user defaults | `id` | none | `email` | (unique `email`) |
| 2 | `reference_routines` | Professional reference library + ingest status | `id` | `created_by → users.id` (SET NULL) | `slug` | `(is_active, ingest_status, style, difficulty)` |
| 3 | `analysis_sessions` | One analysis run: options, job status, privacy audit, error | `id` (UUID text) | `user_id → users.id` (CASCADE); `routine_id → reference_routines.id` (RESTRICT) | none | `(user_id, created_at DESC)`, `(user_id, routine_id, created_at)`, partial `(status)` for active jobs, `(routine_id)` |
| 4 | `metric_scores` | Five metrics + overall per session | `id` | `session_id → analysis_sessions.id` (CASCADE) | `(session_id, metric)` | `(metric, session_id)` |
| 5 | `feedback` | Summary, ranked issues and strengths with time and joint | `id` | `session_id` (CASCADE) | `(session_id, rank)` | `(session_id, start_ms)` |
| 6 | `joint_stats` | Per-joint deviation summary (heatmap, progress by joint) | `(session_id, joint)` | `session_id` (CASCADE) | PK | `(joint, session_id)` |
| 7 | `session_warnings` | Non-fatal warnings (low light, rotated body, ...) | `id` | `session_id` (CASCADE) | `(session_id, code)` | via UNIQUE |

### 4.4 Delete rules (and why)
| Action | Rule | Reason |
|---|---|---|
| Delete a user (`DELETE /auth/me`, guest purge) | `analysis_sessions` rows cascade, and their children cascade. `StorageService` deletes the user's files **first** (database cascade cannot delete files). | FR33, NFR16 |
| Delete a session | Children cascade; `StorageService` removes `tmp_uploads`, `retained`, `results` folders for that id. Processing sessions → `409 SESSION_BUSY`. | FR33 |
| Delete a routine that has sessions | **Blocked by `RESTRICT`**. The service turns this into *deactivation* (`is_active = 0`): the routine disappears from the library but history still resolves it. Hard delete only if no sessions reference it. | History must stay readable |
| Delete the admin who uploaded a routine | `created_by` becomes `NULL` (`SET NULL`). | Routine outlives its uploader |

### 4.5 Why this is in 3NF
**Rule used:** every non-key column depends on *the key, the whole key, and nothing but the key*.

| Table | Functional dependencies | 3NF check |
|---|---|---|
| `users` | `id → all columns`; `email → id` (candidate key) | No non-key attribute determines another. `role`, `is_guest` are independent facts about the account. |
| `reference_routines` | `id → all`; `slug → id` (candidate key) | `has_audio`/`has_video` are stored facts (not derived from a stored path, because paths are not stored). `style` is a plain attribute (no style-level attributes exist yet, so no separate `styles` table is needed; one would be introduced only if styles gained their own columns, e.g. a description). |
| `analysis_sessions` | `id → all` | `error_code` is stored but its **human message is not** (messages live in the code catalogue in `errors.py`), which removes the `error_code → message` transitive dependency. Paths are not stored (derived from `id`). `scoring_version` is a fact about the run, not derivable from other columns. Overall score is **not** a column here (see `metric_scores`). |
| `metric_scores` | `(session_id, metric) → score, weight, available, reason_code, detail_json` | `available` is not derivable from `score` in SQL terms without a rule, but the CHECK pairs them to prevent contradiction. The effective `weight` is stored per row because it depends on *which* metrics were available for that session, not on the metric alone. |
| `feedback` | `id → all`; `(session_id, rank) → id` | `severity` is a fact stored with the item (it depends on difficulty thresholds at the time). Message text is stored because it is the generated artefact (the template text and optional coaching rewrite are two facts about the same item). |
| `joint_stats` | `(session_id, joint) → mean_dev, max_dev, pct_yellow, pct_red` | All four depend on the whole composite key. |
| `session_warnings` | `id → all`; `(session_id, code) → id` | Warning *message text* is not stored (catalogue), so no `code → message` transitive dependency. |

**Normal forms in order.** 1NF: no repeating groups (warnings and metric rows are separate tables; the five metrics are rows, not five columns, so adding a metric needs no schema change). 2NF: composite-key tables (`joint_stats`) have no partial dependencies. 3NF: the checks in the table above.

**Deliberate, documented departures (not violations of the rule, but worth stating in a viva):**
1. **JSON text columns** (`detail_json`, `error_detail`): per-metric sub-scores vary in shape by metric and are only displayed, never filtered or joined. If a sub-score needed querying, it would be promoted to a column or table.
2. **Per-frame time series** (angle deviations per frame, warping path, landmarks) live in `analysis.json` on disk, not in rows: thousands of rows per session add no query value and would bloat SQLite.
3. **`progress_pct` and `stage`** are transient job state kept on the session row (one-to-one with the session), not a separate table, to avoid a join on every poll.
4. **Denormalisation avoided on purpose:** history lists read the overall score with a join on `metric_scores (metric = 'overall')` rather than caching it on the session.

### 4.6 Key queries and the index they use
| Query | Index |
|---|---|
| History list (newest first, paginated) | `ix_sessions_user_created` |
| Progress chart for one metric over time | `ix_sessions_user_created` + `ix_metric_progress` |
| Progress for one routine | `ix_sessions_user_routine` |
| "Active jobs for this user" (limit check) and recovery scan | `ix_sessions_active` (partial) |
| Results page (scores, feedback by time, joints, warnings) | the `UNIQUE`/PK index of each child table on `session_id` |
| Library browse and filter | `ix_routines_browse` |
| Weakest joint over the last N sessions | `ix_joint_progress` |

### 4.7 Streak and badge data (no extra tables in 3A–3C)
Streak = number of consecutive local days (user's `timezone`) ending today or yesterday with at least one `done` session; computed from `analysis_sessions` at read time. Badges (FR37, stretch 3D) would add `badges` and `user_badges` tables in 3D only; nothing in 3A–3C depends on them.

---
## 5. REST API Specification (v1)

> **All numbers in the JSON examples below are illustrative placeholders that show the shape of each field. They are not results, thresholds that have been calibrated, or measurements.** Every threshold is a `PLACEHOLDER` until calibrated in Phase 3 and is read from configuration, not hard-coded.

### 5.1 Conventions
| Topic | Rule |
|---|---|
| Base path | `/api/v1`. Interactive OpenAPI docs at `/docs` (FastAPI) in development. |
| Content types | JSON requests: `application/json`. Uploads: `multipart/form-data`. Responses: `application/json`, except media (`video/mp4`) and PDF (`application/pdf`). |
| Authentication | `Authorization: Bearer <JWT>` (HS256, claims `sub`, `role`, `guest`, `iat`, `exp`, `iss`, `typ=access`; lifetime `JWT_EXPIRE_MINUTES`, default 60, `PLACEHOLDER`). With `AUTH_MODE=off` (3A–3B) the header is optional and every request acts as the seeded `demo` guest. **Media URLs** use a separate short-lived signed token in `?st=` because browser `<video>` cannot send headers (claims `sid`, `kind`, `typ=media`, 15 min). |
| Auth levels | **Public**: no token. **User**: any valid token (registered or guest). **Owner**: user, and the resource's `user_id` must match (else `404`, not `403`, so ids do not leak existence). **Admin**: `role = admin`, else `403`. |
| IDs | `session_id` = UUID4 string; `user.id`, `routine.id` = integers. |
| Times | Durations and offsets in **milliseconds** (`*_ms`) on the learner's original video timeline; `ref_*_ms` on the reference timeline; record timestamps ISO-8601 UTC (`2026-12-11T11:04:09Z`). |
| Pagination | `?page=1&page_size=20` (max 100) → `{ "items": [...], "page": 1, "page_size": 20, "total": 57 }`. |
| Error envelope | Every non-2xx response: `{ "error": { "code": "VIDEO_TOO_SHORT", "message": "...", "hint": "...", "status": 422, "details": { }, "request_id": "..." } }`. `message` is user-facing; `hint` says what to do; `details` carries machine-readable facts for the UI. Messages come from a single catalogue in `errors.py`. |
| Async failures | Failures found **after** the `202` (no person, low light, pipeline error) are delivered as the same `error` object inside the **status response** (`status: "failed"`), never as an HTTP error on the polling call. |
| Idempotency | `DELETE` endpoints are idempotent (`204` even if already gone, for the owner). |
| Rate limits | One active analysis per user (`429 TOO_MANY_ACTIVE_JOBS` with `Retry-After`). Login: `PLACEHOLDER` attempts/minute per IP (`429 RATE_LIMITED`). |
| Privacy | Logs never contain request bodies, filenames, tokens or media. Upload filenames are discarded (not stored, not logged); server names the file `learner.<ext>`. |

### 5.2 Error code catalogue
| Code | HTTP | Raised | User-facing message (catalogue text) | Hint | FR/NFR |
|---|---|---|---|---|---|
| `UNSUPPORTED_FORMAT` | 415 | at upload | "This file type isn't supported." | "Upload an MP4, MOV, AVI or WebM video." | FR2, FR27 |
| `FILE_TOO_LARGE` | 413 | at upload (streaming size guard) | "That file is larger than the {max_mb} MB limit." | "Trim the clip or export at 720p." | FR2, FR27 |
| `VIDEO_TOO_SHORT` | 422 | at upload (probe) | "The video is {duration_s} s long; at least {min_s} s is needed." | "Record the whole routine segment, not just a moment." | FR2, FR27 |
| `VIDEO_TOO_LONG` | 422 | at upload (probe) | "The video is {duration_s} s long; the maximum is {max_s} s." | "Trim to the part you want analysed." | FR2 |
| `VIDEO_UNREADABLE` | 422 | at upload or in job | "We couldn't read frames from this video." | "Re-export the video as MP4 (H.264) and try again." | FR2 |
| `NO_PERSON_DETECTED` | async (stored on session; equals 422) | job, validating stage | "We couldn't find a person in this video." | "Keep your whole body in frame, facing the camera, with nothing blocking the view." | FR7, FR27 |
| `LOW_LIGHT` | async | job, validating stage (very dark **and** low detection) | "The video is too dark for us to track your body." | "Add light in front of you and avoid a bright window behind you." | FR8, FR27 |
| `REFERENCE_DATA_MISSING` | async | job | "The reference routine's data could not be loaded." | "Choose another routine or ask the admin to re-ingest it." | FR3 |
| `PIPELINE_ERROR` | async (500-equivalent) | job (unexpected exception) | "Something went wrong while analysing your video." | "Try again. Your upload has been deleted." | NFR12 |
| `SERVER_RESTARTED` | async | recovery on startup | "The server restarted during your analysis." | "Please upload again." | NFR2 |
| `VALIDATION_ERROR` | 422 | any request body/query/form | "Some fields are invalid." | per-field details | all |
| `BAD_REQUEST` | 400 | malformed multipart/JSON | "The request couldn't be read." | | all |
| `CONSENT_REQUIRED` | 422 | `POST /analysis` without `consent_confirmed=true` | "Please confirm you have permission from everyone in the video." | | Phase 1 legal |
| `MUSIC_SOURCE_UNAVAILABLE` | 422 | `music_source=reference` for a routine without audio, or `upload` without file | "That music option isn't available for this routine." | "Choose 'upload' or 'none'." | FR5 |
| `UNAUTHENTICATED` | 401 | missing/invalid/expired token | "Please sign in." | | FR28 |
| `INVALID_CREDENTIALS` | 401 | login | "Email or password is incorrect." | | FR28 |
| `FORBIDDEN` | 403 | non-admin on admin route | "You don't have permission to do that." | | FR31 |
| `GUEST_MODE_DISABLED` | 403 | `POST /auth/guest` when disabled | "Guest mode is turned off." | | FR28 |
| `NOT_FOUND` | 404 | unknown route/resource or not owner | "We couldn't find that." | | FR3 |
| `EMAIL_TAKEN` | 409 | register | "An account with that email already exists." | | FR28 |
| `SESSION_NOT_READY` | 409 | results/data/report before `done` | "This analysis isn't finished yet." | poll status | FR25 |
| `SESSION_FAILED` | 409 | results/data/report for a failed session | message of the stored `error_code` | | FR27 |
| `SESSION_BUSY` | 409 | delete while processing | "This analysis is still running." | | FR33 |
| `REFERENCE_NOT_READY` | 409 | analysis against a routine still ingesting or inactive | "That routine isn't ready yet." | | FR3 |
| `MEDIA_DELETED` | 410 | media kind that needs the original video | "The original video was deleted, as you chose." | | FR26 |
| `MEDIA_NOT_AVAILABLE` | 404 | kind never produced | "That video isn't available for this session." | | FR21 |
| `TOO_MANY_ACTIVE_JOBS` | 429 | submit while another is active | "You already have an analysis running." | `Retry-After` | B9 |
| `RATE_LIMITED` | 429 | login throttling | "Too many attempts." | | NFR11 |
| `INTERNAL_ERROR` | 500 | unhandled exception in API | "Something went wrong on our side." | | NFR12 |
| `NOT_READY` | 503 | `/health/ready` failing | "The service is not ready." | `details.checks` | NFR3 |

### 5.3 Endpoint index (28 core endpoints + 2 reserved for Phase 3D)
| ID | Method and path | Auth | Phase | Purpose | FR |
|---|---|---|---|---|---|
| A1 | `POST /auth/register` | Public | 3C | Create account | FR28 |
| A2 | `POST /auth/login` | Public | 3C | Get JWT | FR28 |
| A3 | `POST /auth/guest` | Public | 3C | Get JWT for ephemeral guest (demo mode) | FR28 |
| A4 | `GET /auth/me` | User | 3C | Profile | FR28 |
| A5 | `PATCH /auth/me` | User | 3C | Update profile and privacy defaults | FR28 |
| A6 | `DELETE /auth/me` | User | 3C | Delete account and all data | FR33 |
| M1 | `GET /meta` | Public | 3A | Limits, allowed formats, feature flags | FR2, FR4 |
| M2 | `GET /meta/scoring` | Public | 3B | Formulas, default weights, difficulty thresholds | FR34, FR17 |
| L1 | `GET /routines` | Public | 3A | List library with filters | FR3, FR31 |
| L2 | `GET /routines/{routine_id}` | Public | 3A | Routine detail | FR3, FR31 |
| L3 | `GET /routines/{routine_id}/preview` | Public | 3C | Reference preview video (Range) | FR31 |
| L4 | `POST /admin/routines` | Admin | 3C | Upload reference routine (starts ingest job) | FR31 |
| L5 | `PATCH /admin/routines/{routine_id}` | Admin | 3C | Edit metadata, activate/deactivate | FR31 |
| L6 | `DELETE /admin/routines/{routine_id}` | Admin | 3C | Delete, or deactivate if sessions exist | FR31 |
| N1 | `POST /analysis` | User | 3A | Submit video, create job (`202`) | FR1–FR5, FR25–FR27 |
| N2 | `GET /analysis/{session_id}/status` | Owner | 3A | Poll job status/progress/error | FR25, FR27 |
| N3 | `GET /analysis/{session_id}/results` | Owner | 3A (full by 3C) | Scores, timeline, heatmap, coaching, media URLs | FR12–FR24 |
| N4 | `GET /analysis/{session_id}/data` | Owner | 3B | Per-frame deviation and lag series | FR11, FR23 |
| N5 | `GET /analysis/{session_id}/media/{kind}` | Owner or signed token | 3A | Stream result videos (Range) | FR21, FR22, FR26 |
| N6 | `GET /analysis/{session_id}/report.pdf` | Owner | 3C | PDF report | FR30 |
| N7 | `DELETE /analysis/{session_id}` | Owner | 3C | Delete one session and its files | FR33 |
| N8 | `DELETE /analysis/{session_id}/video` | Owner | 3C | Delete retained video now | FR26, FR33 |
| N9 | `GET /analysis` | User | 3C | History list | FR29 |
| P1 | `GET /progress/summary` | User | 3C | Totals, streak, bests, weakest joint | FR29 |
| P2 | `GET /progress/timeseries` | User | 3C | Chart points for a metric | FR29 |
| P3 | `DELETE /progress/history` | User | 3C | Delete all my sessions | FR33 |
| H1 | `GET /health` | Public | 3A | Liveness | NFR3 |
| H2 | `GET /health/ready` | Public | 3A | Readiness (DB, model file, ffmpeg, disk, worker) | NFR3 |
| R1 | `GET /progress/badges` | User | 3D (reserved) | Badges and streak milestones | FR37 |
| R2 | `WS /live` | User | 3D (reserved) | Live webcam skeleton + running score | FR35 |

Note on `3A (full by 3C)` for N3: the results endpoint ships in 3A with `scores` (posture + overall only) and `media`; fields `timeline`, `heatmap` arrive in 3B; `coaching` in 3C. The JSON shape below is the final contract; earlier phases return the missing blocks as `null`, so the frontend never breaks.

### 5.4 Auth

**A1 `POST /auth/register`** → `201`
```json
{ "email": "learner@example.com", "password": "correct-horse-battery", "display_name": "Asha", "timezone": "Asia/Kolkata" }
```
```json
{ "user": { "id": 7, "display_name": "Asha", "role": "learner", "is_guest": false, "timezone": "Asia/Kolkata", "preferred_difficulty": "intermediate", "default_retain_video": false },
  "access_token": "eyJ...", "token_type": "bearer", "expires_in": 3600 }
```
Errors: `409 EMAIL_TAKEN`, `422 VALIDATION_ERROR` (password shorter than `PASSWORD_MIN_LEN`, default 10, `PLACEHOLDER`). Role is always `learner`; **admins are created only by `scripts/seed_demo_data.py`**, never by API.

**A2 `POST /auth/login`** → `200` same body as A1. Request: `{ "email": "...", "password": "..." }`. Errors: `401 INVALID_CREDENTIALS` (same message for unknown email and wrong password), `429 RATE_LIMITED`.

**A3 `POST /auth/guest`** → `201`, empty request body. Creates a `users` row with `is_guest=1`, `display_name="Guest"` and returns the same token body as A1. Guest rows and their data are purged after `GUEST_TTL_DAYS` (default 7, `PLACEHOLDER`) and can be deleted at any time via A6. Error: `403 GUEST_MODE_DISABLED`.

**A4 `GET /auth/me`** → `200` `{ "user": { ... as in A1 ... } }`. Errors: `401`.

**A5 `PATCH /auth/me`** → `200`. Any subset of: `display_name`, `timezone`, `preferred_difficulty`, `default_retain_video`, and (registered users) `current_password` + `new_password`. Errors: `401`, `422`, `403 FORBIDDEN` (guest changing password).

**A6 `DELETE /auth/me?confirm=DELETE`** → `204`. Deletes files first, then the user and, by cascade, all sessions. Error: `422 VALIDATION_ERROR` if `confirm` is missing.

### 5.5 Meta

**M1 `GET /meta`** → `200`
```json
{ "app_version": "0.1.0",
  "auth_mode": "jwt", "guest_mode": true, "llm_enabled": false,
  "limits": { "max_upload_mb": 200, "min_duration_s": 3, "max_duration_s": 120, "max_music_mb": 30 },
  "allowed_video_extensions": [".mp4", ".mov", ".avi", ".webm"],
  "allowed_music_extensions": [".mp3", ".wav", ".m4a", ".ogg"],
  "difficulties": ["beginner", "intermediate", "pro"],
  "default_difficulty": "intermediate",
  "pipeline_fps": 15 }
```
`llm_enabled` is true only when `LLM_ENABLED=true` **and** an API key is configured. The UI uses it to show "Offline coaching" or "AI-rewritten coaching" labels.

**M2 `GET /meta/scoring`** → `200` (feeds the "How scores are computed" section, FR34)
```json
{ "scoring_version": "v1",
  "default_weights": { "posture": 0.25, "synchronization": 0.20, "body_movement": 0.20, "rhythm": 0.15, "balance": 0.20 },
  "weights_rule": "Weights of unavailable metrics are set to 0 and the rest are divided by their sum.",
  "difficulty_thresholds_deg": {
    "beginner":     { "yellow": 20, "red": 35 },
    "intermediate": { "yellow": 15, "red": 30 },
    "pro":          { "yellow": 10, "red": 20 },
    "status": "PLACEHOLDER values, calibrate in Phase 3B" },
  "metrics": [
    { "key": "posture", "label": "Posture", "summary": "Average difference between your joint angles and the reference after alignment.", "formula_md": "..." },
    { "key": "synchronization", "label": "Synchronization", "summary": "How closely your movement timing follows the reference (DTW distance and lag).", "formula_md": "..." },
    { "key": "body_movement", "label": "Body movement", "summary": "Similarity of pose shape and limb paths.", "formula_md": "..." },
    { "key": "rhythm", "label": "Rhythm", "summary": "How well your movement peaks land on the music beats.", "formula_md": "..." },
    { "key": "balance", "label": "Balance", "summary": "Hip sway, torso lean and standing-foot steadiness.", "formula_md": "..." } ],
  "disclaimer": "Scores measure similarity to the chosen reference routine, not artistic quality. Scores have not been validated against human judgement." }
```
(The last sentence is shown **only while** the human-rating study of Phase 1 §3g has not been run.)

### 5.6 Reference library

**L1 `GET /routines?style=&difficulty=&q=&page=&page_size=`** → `200`. Learners/public see only `is_active=1 AND ingest_status='ready'`; an admin may add `include_all=true`.
```json
{ "items": [
    { "id": 3, "slug": "hip-hop-basics-01", "title": "Hip-hop basics 01", "style": "hip-hop", "bpm": 96.0, "difficulty": "beginner",
      "duration_s": 42.5, "has_video": true, "has_audio": true, "ingest_status": "ready", "is_active": true,
      "source": "self_recorded", "attribution": null, "preview_url": "/api/v1/routines/3/preview" } ],
  "page": 1, "page_size": 20, "total": 1 }
```

**L2 `GET /routines/{routine_id}`** → `200` one item as above plus `created_at`. `404 NOT_FOUND` if unknown, or if inactive/not ready and caller is not admin.

**L3 `GET /routines/{routine_id}/preview`** → `200` or `206` (honours `Range`) `video/mp4`. `404 MEDIA_NOT_AVAILABLE` if `has_video=false`.

**L4 `POST /admin/routines`** (Admin) → `202`. Multipart fields: `video` (file, required), `audio` (file, optional; otherwise audio is taken from the video if it has any), `title`, `style`, `bpm` (optional), `difficulty`, `source`, `attribution` (required when `source` is `aist_plus_plus` or `finedance`).
```json
{ "routine": { "id": 4, "slug": "salsa-footwork-02", "title": "Salsa footwork 02", "style": "salsa", "difficulty": "intermediate",
               "ingest_status": "processing", "is_active": false },
  "status_url": "/api/v1/routines/4" }
```
The ingest job (same worker) extracts pose at `pipeline_fps`, normalises, runs librosa beat tracking if audio exists, writes `pose.json`, then sets `ingest_status='ready'` (or `'failed'` + `ingest_error_code`). Errors: `403 FORBIDDEN`, `401`, `413/415/422` as in N1, `422 VALIDATION_ERROR` with `details.field="title"` if the generated slug already exists.

**L5 `PATCH /admin/routines/{routine_id}`** → `200`. Any of `title`, `style`, `bpm`, `difficulty`, `attribution`, `is_active`.

**L6 `DELETE /admin/routines/{routine_id}`** → `200` `{ "action": "deactivated" | "deleted" }`. Deactivated when sessions reference it (FK `RESTRICT`), hard-deleted (with its files) otherwise.

### 5.7 Analysis

**N1 `POST /analysis`** (User) → `202`
Multipart form fields:

| Field | Type | Required | Notes |
|---|---|---|---|
| `video` | file | yes | `.mp4 .mov .avi .webm`; ≤ `max_upload_mb`; duration within limits |
| `routine_id` | int | yes | must exist, be active and `ready` |
| `difficulty` | enum | no | default = user's `preferred_difficulty` |
| `music_source` | enum: `reference`, `upload`, `none` | no | default `reference` if routine has audio, else `none` |
| `music` | file | only if `music_source=upload` | `.mp3 .wav .m4a .ogg`, ≤ `max_music_mb` |
| `retain_video` | bool | no | default = user's `default_retain_video` (false) |
| `mirror` | bool | no | swap left/right of the learner pose (R8) |
| `consent_confirmed` | bool | yes | must be `true` |

```json
{ "session_id": "7b1f6a4e-2c1d-4a53-9e0b-5f3c8d2a91e4", "status": "queued", "stage": "queued", "progress_pct": 0,
  "status_url": "/api/v1/analysis/7b1f6a4e-2c1d-4a53-9e0b-5f3c8d2a91e4/status",
  "poll_after_ms": 1000 }
```
**Synchronous failure payloads** (nothing is stored; the temp upload is deleted before responding):
```json
{ "error": { "code": "UNSUPPORTED_FORMAT", "status": 415, "message": "This file type isn't supported.",
             "hint": "Upload an MP4, MOV, AVI or WebM video.",
             "details": { "received_extension": ".mkv", "allowed": [".mp4", ".mov", ".avi", ".webm"] }, "request_id": "r-91c2" } }
```
```json
{ "error": { "code": "FILE_TOO_LARGE", "status": 413, "message": "That file is larger than the 200 MB limit.",
             "hint": "Trim the clip or export at 720p.", "details": { "max_mb": 200 }, "request_id": "r-91c3" } }
```
```json
{ "error": { "code": "VIDEO_TOO_SHORT", "status": 422, "message": "The video is 1.8 s long; at least 3 s is needed.",
             "hint": "Record the whole routine segment, not just a moment.", "details": { "duration_s": 1.8, "min_duration_s": 3 }, "request_id": "r-91c4" } }
```
Other errors: `401`, `404 NOT_FOUND` (unknown `routine_id`), `409 REFERENCE_NOT_READY`, `422 CONSENT_REQUIRED | MUSIC_SOURCE_UNAVAILABLE | VIDEO_UNREADABLE | VIDEO_TOO_LONG | VALIDATION_ERROR`, `429 TOO_MANY_ACTIVE_JOBS`. The `413` is produced **while streaming**: the server stops reading once the byte counter passes the limit, deletes the partial file and replies; it does not buffer the entire file in memory. Format is decided from file content (container probe), not only the extension or client MIME type.

**N2 `GET /analysis/{session_id}/status`** (Owner) → `200`
Running:
```json
{ "session_id": "7b1f...91e4", "status": "processing", "stage": "pose_extraction", "progress_pct": 34,
  "created_at": "2026-12-11T11:04:09Z", "started_at": "2026-12-11T11:04:10Z", "finished_at": null,
  "stages": ["validating", "pose_extraction", "preprocessing", "alignment", "metrics", "feedback", "rendering"],
  "error": null, "results_url": null, "poll_after_ms": 1500 }
```
Done: `"status": "done", "stage": "finished", "progress_pct": 100, "results_url": "/api/v1/analysis/7b1f...91e4/results"`.

Failed, **no person**:
```json
{ "session_id": "7b1f...91e4", "status": "failed", "stage": "validating", "progress_pct": 10,
  "finished_at": "2026-12-11T11:04:15Z", "results_url": null,
  "error": { "code": "NO_PERSON_DETECTED", "status": 422, "message": "We couldn't find a person in this video.",
             "hint": "Keep your whole body in frame, facing the camera, with nothing blocking the view.",
             "details": { "sampled_frames": 30, "frames_with_person": 1, "detected_ratio": 0.03, "min_required_ratio": 0.5 } },
  "upload_deleted": true }
```
Failed, **low light**:
```json
{ "session_id": "7b1f...91e4", "status": "failed", "stage": "validating", "progress_pct": 10, "results_url": null,
  "error": { "code": "LOW_LIGHT", "status": 422, "message": "The video is too dark for us to track your body.",
             "hint": "Add light in front of you and avoid a bright window behind you.",
             "details": { "median_brightness": 31, "min_brightness": 50, "detected_ratio": 0.12, "scale": "0-255 luma, PLACEHOLDER thresholds" } },
  "upload_deleted": true }
```
`upload_deleted` is `true` once the temp upload is gone (always true for failed jobs; for done jobs true unless `retain_video`). Errors: `401`, `404 NOT_FOUND`.

**Failure policy for low light (FR8 vs FR27 reconciled):** low light is a **warning** (`LOW_LIGHT` in `warnings`) when tracking still succeeds; it is a **failure** only when brightness is below the failure threshold **and** the detected-frame ratio is also below `MIN_DETECT_RATIO`. If the detected ratio is low and brightness is fine, the error is `NO_PERSON_DETECTED`. All three thresholds are `PLACEHOLDER` and calibrated by `ROB-01`.

**N3 `GET /analysis/{session_id}/results`** (Owner) → `200` when `status=done`; `409 SESSION_NOT_READY` (`details.status`) while queued/processing; `409 SESSION_FAILED` (with the same `error` object as N2) when failed.
```json
{
  "session": { "id": "7b1f...91e4", "status": "done", "created_at": "2026-12-11T11:04:09Z", "finished_at": "2026-12-11T11:05:02Z",
               "difficulty": "intermediate", "music_source": "reference", "retain_video": false, "mirror": false,
               "scoring_version": "v1", "llm_status": "disabled", "video_duration_s": 42.3,
               "routine": { "id": 3, "title": "Hip-hop basics 01", "style": "hip-hop", "bpm": 96.0, "difficulty": "beginner" } },
  "scores": {
    "overall": { "score": 72.4 },
    "metrics": [
      { "key": "posture", "label": "Posture", "score": 68.0, "weight": 0.25, "available": true,
        "detail": { "by_joint_group_deg": { "spine": 6.1, "shoulders": 9.4, "elbows": 17.2, "knees": 8.8 } } },
      { "key": "synchronization", "label": "Synchronization", "score": 75.5, "weight": 0.20, "available": true,
        "detail": { "dtw_distance_norm": 0.21, "mean_lag_ms": 120, "p90_abs_lag_ms": 310, "band_hit_ratio": 0.02 } },
      { "key": "body_movement", "label": "Body movement", "score": 79.1, "weight": 0.20, "available": true, "detail": { "pose_cosine": 0.93, "limb_path_cosine": 0.88 } },
      { "key": "rhythm", "label": "Rhythm", "score": null, "weight": 0.0, "available": false, "reason_code": "NO_MUSIC",
        "reason_message": "Not available: no music was provided.", "detail": null },
      { "key": "balance", "label": "Balance", "score": 70.2, "weight": 0.20, "available": true, "detail": { "hip_sway": 0.07, "torso_lean_deg": 4.5, "foot_stability": 0.81 } } ] },
  "warnings": [ { "code": "LOW_LIGHT", "message": "The video is dim; tracking may be less accurate.", "detail": { "median_brightness": 62 } } ],
  "timeline": [
    { "id": 1, "rank": 1, "kind": "issue", "metric": "posture", "joint": "left_elbow", "severity": "major",
      "start_ms": 11800, "end_ms": 13400, "ref_start_ms": 11200, "deviation": -25.0, "unit": "deg",
      "text": "Your left elbow is about 25 degrees lower than the reference at 0:12." } ],
  "heatmap": [ { "joint": "left_elbow", "mean_dev_deg": 17.2, "max_dev_deg": 31.0, "pct_yellow": 0.22, "pct_red": 0.11, "severity": "minor" } ],
  "coaching": { "text_source": "template",
                "summary": "Good overall shape. Focus on keeping both elbows higher and landing the second beat of each phrase.",
                "strengths": [ { "rank": 5, "metric": "balance", "text": "Your standing leg stayed steady through the whole routine." } ] },
  "media": {
    "side_by_side":   { "available": true,  "url": "/api/v1/analysis/7b1f...91e4/media/side_by_side?st=eyJ...",   "expires_in_s": 900, "content": "skeleton_only" },
    "ghost_overlay":  { "available": true,  "url": "/api/v1/analysis/7b1f...91e4/media/ghost_overlay?st=eyJ...",  "expires_in_s": 900, "content": "skeleton_only" },
    "ghost_on_video": { "available": false, "reason": "NOT_RETAINED" },
    "original":       { "available": false, "reason": "NOT_RETAINED" } },
  "pdf_url": "/api/v1/analysis/7b1f...91e4/report.pdf",
  "disclaimer": "Scores measure similarity to the chosen reference routine, not artistic quality."
}
```
Rules: (1) `timeline` contains `kind=issue` items (sorted by `start_ms`); `coaching.strengths` contains `kind=strength`; `coaching.summary` is the `kind=summary` row. (2) `text` = `text_coaching` if present, else `text_template`. (3) The `rhythm` row proves the "weights renormalised" rule: its `weight` is 0 and the other four weights shown are the **effective** (renormalised) values. (4) `media.*.content` is `skeleton_only` or `video` so the UI can say which one the user is watching.

**N4 `GET /analysis/{session_id}/data?stride=1`** (Owner) → `200` the per-frame arrays behind the timeline, loaded from `analysis.json`:
```json
{ "fps": 15, "frame_count": 635, "stride": 1, "trim": { "start_ms": 600, "end_ms": 42000 },
  "t_ms": [600, 666, 733], "lag_ms": [ 80, 90, 110 ],
  "joint_dev_deg": { "left_elbow": [12.1, 14.0, 22.5], "right_elbow": [3.2, 2.8, 4.0] },
  "severity": { "left_elbow": [0, 0, 1], "right_elbow": [0, 0, 0] },
  "beats_ms": [ 500, 1125, 1750 ], "velocity_peaks_ms": [ 560, 1190, 1800 ] }
```
`severity` per frame: 0 = green, 1 = yellow, 2 = red. `rhythm`-related arrays are empty when music is unavailable. Errors: `409 SESSION_NOT_READY`, `404`.

**N5 `GET /analysis/{session_id}/media/{kind}`** → `200` or `206` with `Accept-Ranges: bytes`, `Content-Type: video/mp4`, `Cache-Control: private, no-store`. `kind` ∈ `side_by_side`, `ghost_overlay`, `ghost_on_video`, `original`. Auth: `Authorization` header **or** `?st=<signed token>` bound to that session and kind.

| kind | Contains | Exists when |
|---|---|---|
| `side_by_side` | Learner skeleton (left) and reference skeleton (right) on a dark canvas, joints coloured red/yellow/green. **No camera pixels.** | always after `done` (FR21) |
| `ghost_overlay` | Learner skeleton with the DTW-aligned professional skeleton as a translucent ghost, on a dark canvas. **No camera pixels.** | always after `done` (FR22) |
| `ghost_on_video` | Same overlay drawn over the learner's real frames. | only if `retain_video=true`; deleted by N7/N8 |
| `original` | The uploaded file (download, not guaranteed browser-playable). | only if `retain_video=true`; deleted by N7/N8 |

Errors: `401` (bad/expired `st`), `404 MEDIA_NOT_AVAILABLE`, `410 MEDIA_DELETED`, `416` for an unsatisfiable range. Encoding is H.264 `yuv420p` with `faststart` via ffmpeg for browser playback (encoder availability on Windows is `VERIFY` in 3A; fallback WebM).

**N6 `GET /analysis/{session_id}/report.pdf`** → `200 application/pdf`, `Content-Disposition: attachment; filename="dancecoach-report-<yyyymmdd>.pdf"` (the filename never contains the user's name, email or upload name). `409 SESSION_NOT_READY`, `409 SESSION_FAILED`.
**PDF contents (decision D10):** title, date, routine title/style/BPM, difficulty, scoring version; overall score and five metric scores with weights; vector radar chart of the five metrics; per-joint bar chart (`joint_stats`); coaching summary and top-N ranked issues with timestamps; **generic 2D stick-figure body diagram coloured by joint severity**; for the top 3 issues a pair of **stick-figure drawings** (learner vs reference pose at that moment, drawn from landmark numbers on a plain background); warnings; the "similarity not quality / not validated" disclaimer. **The PDF never contains a video frame, a thumbnail, a face or a raster image of the user, whether or not `retain_video` is true.** It is built with ReportLab vector drawing only, so a test (`UT-PDF-01`) can assert the file contains zero image XObjects.

**N7 `DELETE /analysis/{session_id}`** → `204`. `409 SESSION_BUSY` if queued/processing.
**N8 `DELETE /analysis/{session_id}/video`** → `204`. Deletes `original` and `ghost_on_video`, sets `video_deleted_at`, sets `retain_video=0`. Skeleton-only videos and scores stay.

**N9 `GET /analysis?page=&page_size=&routine_id=&status=`** → `200`
```json
{ "items": [ { "session_id": "7b1f...91e4", "created_at": "2026-12-11T11:04:09Z", "status": "done",
               "routine": { "id": 3, "title": "Hip-hop basics 01" }, "difficulty": "intermediate",
               "overall_score": 72.4, "error_code": null, "video_retained": false } ],
  "page": 1, "page_size": 20, "total": 1 }
```

### 5.8 Progress

**P1 `GET /progress/summary`** → `200`
```json
{ "sessions_total": 12, "sessions_done": 10, "streak_days": 3, "longest_streak_days": 5,
  "latest_overall": 72.4, "best_overall": 81.0, "average_last_5": 70.8,
  "latest_by_metric": { "posture": 68.0, "synchronization": 75.5, "body_movement": 79.1, "rhythm": null, "balance": 70.2 },
  "weakest_joint_recent": { "joint": "left_elbow", "mean_dev_deg": 17.2, "sessions_considered": 5 } }
```

**P2 `GET /progress/timeseries?metric=overall&routine_id=&from=&to=&limit=200`** → `200`
```json
{ "metric": "overall", "points": [ { "session_id": "7b1f...91e4", "at": "2026-12-11T11:04:09Z", "score": 72.4, "routine_id": 3, "difficulty": "intermediate" } ] }
```
Points from sessions with different `difficulty` or `scoring_version` are flagged so the chart can mark them (scores are not strictly comparable across difficulty modes). `422` for an unknown `metric`.

**P3 `DELETE /progress/history`** → `204`. Deletes every session (rows and files) of the user; the account stays. `409 SESSION_BUSY` if one is running.

### 5.9 Health

**H1 `GET /health`** → `200` `{ "status": "ok", "version": "0.1.0" }`.
**H2 `GET /health/ready`** → `200` or `503 NOT_READY`
```json
{ "status": "ready",
  "checks": { "database": "ok", "pose_model_file": "ok", "ffmpeg": "ok", "disk_free_mb": 20480, "worker": "alive", "llm": "disabled" } }
```
`llm` never causes `503`; it reports `disabled`, `not_configured` or `configured`.

### 5.10 Reserved Phase 3D endpoints (documented now so nothing in 3A–3C blocks them)
- **R1 `GET /progress/badges`** → `{ "badges": [ { "code": "FIRST_SESSION", "earned_at": "..." } ], "streak_days": 3 }` (adds `badges`, `user_badges` tables in 3D).
- **R2 `WS /live`**: client sends downscaled JPEG frames *locally to the same machine only*; server returns `{ "t_ms": 123, "landmarks": [...], "running_score": 71.0 }`. Frames are not stored. Design is intentionally minimal; it will be reviewed again before 3D starts.
- FR36 (style classifier) has **no endpoint**: it is an offline training/evaluation script (`backend/scripts/train_style_classifier.py`, 3D).

### 5.11 Outbound contract: the only data that may leave the machine (Claude API, optional)
`LlmClient.build_payload()` builds the payload from an **allow-list Pydantic model with `extra="forbid"`**; there is no code path that attaches files, images, base64, user ids, emails, names, session ids or file names.
```json
{ "schema": "dancecoach.feedback.v1",
  "difficulty": "intermediate",
  "routine": { "style": "hip-hop", "bpm": 96.0 },
  "scores": { "overall": 72.4, "posture": 68.0, "synchronization": 75.5, "body_movement": 79.1, "rhythm": null, "balance": 70.2 },
  "items": [ { "rank": 1, "kind": "issue", "metric": "posture", "joint": "left_elbow", "start_s": 11.8, "end_s": 13.4,
               "deviation": -25.0, "unit": "deg", "severity": "major",
               "template_text": "Your left elbow is about 25 degrees lower than the reference at 0:12." } ],
  "style_instructions": "Rewrite each item in a friendly, encouraging coaching tone. Keep every number and joint name unchanged. Do not add new facts." }
```
Expected reply (validated with a Pydantic schema; forced tool-use JSON schema, or native structured output if the pinned SDK supports it, `VERIFY` in 3C):
```json
{ "summary": "string, at most 400 chars", "items": [ { "rank": 1, "text": "string, at most 400 chars" } ] }
```
Validation: ranks must be a subset of the sent ranks; texts are length-capped; numbers in the rewrite must match the numbers sent (regex check) or that item falls back to its template. Timeout `LLM_TIMEOUT_S` (default 20, `PLACEHOLDER`), one retry. **Any failure** → `llm_status='failed'`, warning `LLM_FALLBACK_USED`, template text used, the session still succeeds (NFR14). Test `UT-FB-03` captures the outbound request with a mock transport and asserts the key set equals the allow-list and no value is a base64/long binary-like string.

---
## 6. UI Wireframes (screen by screen)

### 6.1 Design tokens
Direction: **dark navy base, purple brand, pink and teal accents, rounded cards, restrained glow**, deliberately not the default "white card on grey" template look. Severity colours (green/yellow/red) are kept separate from the brand pink so "pink" never reads as "error".

| Token | Value | Use |
|---|---|---|
| `--bg-base` | `#0B1026` | page background |
| `--bg-surface` | `#141B3D` | cards |
| `--bg-raised` | `#1C2552` | inputs, hovered cards, modals |
| `--border-subtle` | `#2A3470` | decorative dividers |
| `--border-control` | `#5C69B5` | input/button outlines (needs ≥ 3:1 for UI components) |
| `--text-primary` | `#E8EAF6` | body and headings |
| `--text-muted` | `#A3ABD1` | secondary text |
| `--purple-600` | `#6D28D9` | primary buttons (white text) |
| `--purple-500` | `#7C3AED` | brand fills, gauge track gradient start |
| `--purple-300` | `#B79CFF` | links, focus ring, chart line 1 |
| `--pink-400` | `#FF5CA8` | accent: highlights, gauge gradient end, chart line 2 |
| `--teal-400` | `#2DD4BF` | accent: positive trends, ghost skeleton, chart line 3 |
| `--ok` | `#34D399` | severity: on track (green) |
| `--warn` | `#FBBF24` | severity: check (yellow) |
| `--bad` | `#FB7185` | severity: fix (red) |
| Radius | card `20px`, control `14px`, chip `999px` | rounded look |
| Elevation | `0 0 0 1px rgba(124,58,237,.30), 0 12px 32px rgba(0,0,0,.35)` | cards |
| Gradient | `135deg, --purple-500 → --pink-400` | hero, gauge arc |
| Fonts | Headings: Space Grotesk; body: Inter; numbers: tabular-nums. **Self-hosted** with `@fontsource` packages (no Google Fonts request, so no third-party network call from the page). | |
| Motion | micro `150 ms`, card `250 ms`, gauge fill `700 ms ease-out`, list stagger `40 ms`. `@media (prefers-reduced-motion: reduce)` disables all non-essential motion. | |
| Breakpoints | `sm 640`, `md 768`, `lg 1024`, `xl 1280` (Tailwind defaults) | |

**Contrast ratios computed during Phase 2** (WCAG 2.x relative-luminance formula, calculated by script from the hex values above, not estimated):

| Foreground on background | Ratio | Meets |
|---|---|---|
| text-primary on bg-base | 15.70 : 1 | AA, AAA |
| text-primary on bg-surface | 13.98 : 1 | AA, AAA |
| text-muted on bg-base / bg-surface / bg-raised | 8.33 / 7.42 / 6.48 : 1 | AA, AAA (normal text) |
| pink-400 on bg-base / bg-surface | 6.58 / 5.86 : 1 | AA |
| teal-400 on bg-base / bg-surface | 10.11 / 9.00 : 1 | AA, AAA |
| purple-300 on bg-base / bg-surface | 8.25 / 7.35 : 1 | AA, AAA |
| white on purple-600 (button) | 7.10 : 1 | AA, AAA |
| bg-base on pink-400 / teal-400 (button text) | 6.58 / 10.11 : 1 | AA |
| ok, warn, bad on bg-surface | 8.71 / 10.03 / 6.22 : 1 | AA |
| border-control on bg-base / bg-surface | 3.71 / 3.30 : 1 | ≥ 3:1 for UI components (WCAG 1.4.11) |

These pass on paper; the real check is the contrast test `UI-05` run on the built pages (NFR5), not this table.

**Non-colour encoding of severity (NFR5):** every red/yellow/green use also carries a shape and a word: `●` On track, `▲` Check, `■` Fix (in joint chips, timeline markers, legend, heatmap table view and PDF).

**Global elements (all screens):** top nav (Logo, Analyse, Library, Progress, Profile/Login), skip-to-content link, visible focus ring (`2px --purple-300` + `2px` offset), footer line "Your video is processed on this computer and deleted after analysis unless you choose to keep it." Toasts for non-blocking messages (`role="status"`); blocking problems use an inline `ErrorBanner` (`role="alert"`).

### 6.2 Screen map

```mermaid
flowchart LR
    LAND["Landing /"] --> AN["Analyse /analyse"]
    LAND --> LIB["Library /library"]
    LAND --> LOGIN["Login /login"]
    LIB -->|"Practise this routine"| AN
    AN -->|"202 session id"| PROC["Processing view /results/:id while queued or processing"]
    PROC -->|"status done"| RES["Results /results/:id"]
    PROC -->|"status failed"| ERR["Error state with fix tips, back to Analyse"]
    ERR --> AN
    RES -->|"PDF"| PDF["Download report.pdf"]
    RES --> PRO["Progress /progress"]
    PRO -->|"open a past session"| RES
    LOGIN --> PRF["Profile /profile"]
    PRF -->|"delete data"| PRO
    ADM["Admin panel inside Library, role admin only"] -.-> LIB
```

### 6.3 Landing (`/`)
**Purpose:** explain what the app does and the privacy promise; one clear call to action. **FRs:** supports FR1, FR27 tips, NFR4.

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ ◈ DanceCoach AI        Analyse   Library   Progress          [Log in]      │
├────────────────────────────────────────────────────────────────────────────┤
│  HERO (gradient glow, purple→pink)                                         │
│  ┌──────────────────────────────────────┐  ┌────────────────────────────┐  │
│  │ Learn from the pros,                 │  │  looping skeleton demo     │  │
│  │ privately.                           │  │  learner vs ghost (SVG     │  │
│  │ Upload a dance clip. Get joint-by-   │  │  animation, no real video) │  │
│  │ joint feedback with timestamps.      │  │                            │  │
│  │ [ Analyse my dance ]  [ Try as guest]│  └────────────────────────────┘  │
│  └──────────────────────────────────────┘                                  │
├────────────────────────────────────────────────────────────────────────────┤
│  HOW IT WORKS   (1) Pick a routine → (2) Upload → (3) Get coaching        │
├────────────────────────────────────────────────────────────────────────────┤
│  FIVE THINGS WE CHECK   [Posture][Sync][Movement][Rhythm][Balance] chips  │
├────────────────────────────────────────────────────────────────────────────┤
│  PRIVACY STRIP  "Processed locally · deleted after analysis · only numbers │
│  ever leave this computer, and only if you switch AI rewriting on"         │
├────────────────────────────────────────────────────────────────────────────┤
│  FILMING TIPS   full body in frame · front-facing · steady camera · light  │
│                 in front of you · one person only                          │
└────────────────────────────────────────────────────────────────────────────┘
```
- **Components:** `Hero`, `StepCards`, `MetricChips`, `PrivacyStrip`, `TipsList`, primary `Button`, secondary `GhostButton`.
- **Data:** `GET /meta` (shows live limits in tips: max size/duration; `guest_mode` decides whether "Try as guest" shows).
- **States:** loading (skeleton for the limits text only; page is static otherwise); error from `/meta` is silent with sensible defaults and a small "couldn't reach the server" badge.
- **Responsive:** hero stacks vertically under `md`; CTA buttons become full-width; steps become a vertical list.
- **Accessibility:** the SVG demo has `aria-hidden` plus a text alternative sentence; animation pauses under reduced-motion.

### 6.4 Analyse (`/analyse`)
**Purpose:** choose routine, upload, options, submit, watch progress. **FRs:** FR1–FR5, FR25–FR27, NFR4.

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ NAV                                                                        │
├───────────────────────────────────────────────┬────────────────────────────┤
│ 1  CHOOSE A ROUTINE                           │  BEFORE YOU FILM           │
│ [search…] [style ▾] [difficulty ▾]            │  ✓ whole body in frame     │
│ ┌────────┐ ┌────────┐ ┌────────┐              │  ✓ face the camera         │
│ │Hip-hop │ │Salsa   │ │Bollywood│  ← cards    │  ✓ camera does not move    │
│ │basics  │ │footwork│ │ 01      │  (radio     │  ✓ light in front of you   │
│ │96 BPM  │ │ 92 BPM │ │ 110 BPM │   group)    │  ✓ only one person         │
│ │▶ prev  │ │▶ prev  │ │▶ prev   │              │  Limits: MP4/MOV/AVI/WebM, │
│ └────────┘ └────────┘ └────────┘              │  3–120 s, up to 200 MB     │
├───────────────────────────────────────────────┤                            │
│ 2  YOUR VIDEO                                 │  (values read from /meta)  │
│ ┌───────────────────────────────────────────┐ │                            │
│ │  ⬆ Drop a video here, or  [Browse files]  │ │                            │
│ │  [ Upload ]  [ Webcam (Phase 3D, disabled)]│ │                            │
│ └───────────────────────────────────────────┘ │                            │
│ file chip: dance.mp4 · 38.2 MB · 0:42  [✕]    │                            │
├───────────────────────────────────────────────┤                            │
│ 3  OPTIONS                                    │                            │
│ Difficulty  (•)Beginner ( )Intermediate ( )Pro│                            │
│ Music       (•)Use routine's music ( )Upload  │                            │
│             ( )No music (rhythm score skipped)│                            │
│ [ ] Mirror my video (if you faced it like a   │                            │
│     mirror)                                   │                            │
│ [ ] Keep my video after analysis (default off)│                            │
│     ⓘ Without this, your video is deleted as  │                            │
│       soon as analysis ends.                  │                            │
│ [✓] I have permission from everyone in the    │                            │
│     video.  (required)                        │                            │
├───────────────────────────────────────────────┴────────────────────────────┤
│                           [ Start analysis ]  (disabled until 1+2+consent) │
└────────────────────────────────────────────────────────────────────────────┘
```
**Flow and states**
| State | What the user sees |
|---|---|
| Empty | No routine selected, no file: submit disabled, helper text lists what is missing. |
| Routines loading | 3 card skeletons. Routines empty: "No routines yet. Ask an admin to upload one" (+ link to Library for admins). |
| File chosen | Client-side pre-check (extension, size, duration via `<video>` metadata) shows a **warning chip early**, but the server decision is authoritative. |
| Uploading | Progress bar (bytes), `Cancel` (aborts request, server deletes partial file). |
| Processing (same page, replaces the form) | `Stepper` with the 7 stages from the status response, an overall progress bar, current stage text, "This runs on your computer; you can leave this page and come back from Progress." Polling every `poll_after_ms`. |
| Error (sync or async) | `ErrorBanner` showing `message` + `hint` from the API, a small **tip card matched to the error code** (e.g. `LOW_LIGHT` shows a lighting tip), and buttons `Try again` / `Choose another video`. Codes handled: `UNSUPPORTED_FORMAT`, `FILE_TOO_LARGE`, `VIDEO_TOO_SHORT`, `VIDEO_TOO_LONG`, `VIDEO_UNREADABLE`, `NO_PERSON_DETECTED`, `LOW_LIGHT`, `TOO_MANY_ACTIVE_JOBS`, `CONSENT_REQUIRED`, `MUSIC_SOURCE_UNAVAILABLE`, generic fallback for others. |
| Done | Auto-navigates to `/results/:id`. |

- **Components:** `RoutinePicker` (radio-group cards), `VideoDropzone`, `OptionsForm`, `ConsentCheckbox`, `UploadProgress`, `JobStepper`, `ErrorBanner`.
- **API:** `GET /meta`, `GET /routines`, `POST /analysis`, `GET /analysis/{id}/status`.
- **Responsive:** `lg+` two columns (form + tips); below `lg` tips collapse into an accordion above the form; routine cards become a horizontal scroll-snap row under `sm`.
- **Accessibility:** dropzone is a real `<button>`/file input; radio groups have fieldset legends; progress uses `role="progressbar"` with `aria-valuenow`; stage changes announced via `aria-live="polite"`.

### 6.5 Results (`/results/:id`)
**Purpose:** show scores, where and how the learner differed, and what to do next. **FRs:** FR12–FR14, FR16, FR17, FR21–FR24, FR30, FR34, NFR13.

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ NAV                                                                        │
│ Hip-hop basics 01 · Intermediate · 11 Dec 2026, 4:34 pm    [Download PDF] │
│ ⚠ Warnings: dim lighting may reduce accuracy  [details]   (only if any)   │
├──────────────────────┬─────────────────────────────────────────────────────┤
│   SCORE GAUGE        │  METRIC CARDS (5)                                   │
│    ╭───────╮         │ ┌─────────┐┌─────────┐┌─────────┐┌─────────┐┌─────┐ │
│   ╱   72    ╲        │ │Posture  ││Sync     ││Movement ││Rhythm   ││Balan│ │
│  │  /100     │       │ │ 68  ▲   ││ 75  ●   ││ 79  ●   ││ — n/a   ││ 70 ▲│ │
│   ╲ Overall ╱        │ │w 25%    ││w 20%    ││w 20%    ││no music ││w 20%│ │
│    ╰───────╯         │ │[How?]   ││[How?]   ││[How?]   ││         ││[How]│ │
│ "similarity to the   │ └─────────┘└─────────┘└─────────┘└─────────┘└─────┘ │
│  reference"          │  (weights shown are the effective, renormalised ones)│
├──────────────────────┴─────────────────────────────┬───────────────────────┤
│ VIDEO PLAYER (tabs: Ghost overlay | Side by side | │ BODY HEATMAP          │
│                      [Your video + ghost] if kept) │   ○ head              │
│ ┌────────────────────────────────────────────────┐ │  ●─┼─▲   shoulders    │
│ │  skeleton canvas: learner (white) + ghost (teal)│ │   │ ▲ elbows         │
│ │  joints coloured ● green  ▲ yellow  ■ red        │ │  ■─┴─●  hips/knees   │
│ └────────────────────────────────────────────────┘ │  tap a joint → filter │
│ ▶ ⏸  0:12 / 0:42   speed [0.25× 0.5× 1×]  [↻ loop] │  [View as table]      │
│ TIMELINE (clickable)                               │                       │
│ 0:00 ──■──────▲───■────────▲──────────── 0:42      │ COACHING PANEL        │
│        ↑ markers = problem moments (shape + colour)│ Summary text…         │
│ [Joint filter chips: All | Elbows | Knees | …]     │ ■ 0:12 Left elbow 25° │
│                                                    │   lower than ref [▶]  │
│                                                    │ ▲ 0:27 Late by 0.3 s  │
│                                                    │ ● Strength: balance   │
│                                                    │ [AI-rewritten | Offline]│
├────────────────────────────────────────────────────┴───────────────────────┤
│ ▸ How scores are computed (accordion; formulas + weights from /meta/scoring)│
│ Disclaimer: similarity to the chosen reference, not artistic quality.       │
│ [ Analyse again ]  [ Delete this session ]  [ Delete my video now ] (if kept)│
└────────────────────────────────────────────────────────────────────────────┘
```
- **Score gauge** (`ScoreGauge`): SVG arc 0–100, gradient purple→pink, animates from 0 over 700 ms (instant under reduced motion), centre number in tabular numerals, text `aria-label="Overall score 72 out of 100"`.
- **Metric cards** (`MetricCard` ×5): label, score, severity glyph (`●/▲/■` from score bands, `PLACEHOLDER` bands), effective weight, `How?` link opening the formula accordion at that metric; unavailable metric shows "Not available" + reason (e.g. "no music"), grey, with weight `0%`.
- **Ghost-overlay player** (`GhostPlayer`): `<video>` element fed by signed URLs from `media`; tabs switch between `ghost_overlay`, `side_by_side`, and (only if kept) `ghost_on_video`. Label under the player states "Skeleton view: your camera video is not shown" or "Your video with ghost overlay". Keyboard: `Space` play/pause, `←/→` ±1 s, `J/K/L` standard shuttle optional.
- **Clickable timeline** (`Timeline`): horizontal track built from `timeline` items; markers are `<button>`s with `aria-label="Fix: left elbow, 0:12"`; click seeks the video to `start_ms` (and the reference tab to `ref_start_ms`), highlights the matching feedback row, and **arms the slow-motion loop** for that segment (FR24). A thin coloured strip beneath uses `/data` per-frame severity for a density view. Filter chips narrow markers by joint.
- **Slow-motion loop** (FR24): speed buttons set `playbackRate` (0.25, 0.5, 1); `↻ loop` loops `[start_ms − pad, end_ms + pad]` with `pad` `PLACEHOLDER` (default 500 ms); client-side only, no endpoint.
- **Body heatmap** (`BodyHeatmap`): front-view body diagram in SVG with 11 joint nodes coloured by `heatmap[].severity` and sized by `mean_dev_deg`; hover/focus shows value; click filters timeline and coaching; **"View as table"** toggle gives the same data as a sortable table (a11y and copy/paste).
- **Coaching panel** (`CoachingPanel`): summary, ranked issues (each: severity glyph, time, text, `▶` jump button), strengths; a small badge "AI-rewritten" (when `text_source=llm`) or "Offline coaching" (templates). If LLM failed: "AI rewrite unavailable, showing standard coaching".
- **PDF download:** button calls `GET report.pdf` with the bearer header, saves a blob; busy spinner; error toast on failure.
- **API:** `GET /analysis/{id}/results`, `GET /analysis/{id}/data` (timeline density, 3B), `GET /meta/scoring` (accordion), media URLs, `report.pdf`, `DELETE /analysis/{id}`, `DELETE /analysis/{id}/video`.
- **States:** *Loading:* gauge ring skeleton, card skeletons, player placeholder. *Processing/queued* (user lands here from history or reload): shows the same `JobStepper` as Analyse. *Failed session:* `ErrorBanner` with the stored message + hint, `Analyse again`. *Empty timeline* (no issues found): positive empty state "No major problem moments found for this routine" (still shows strengths). *Media expired (`401` on signed URL):* the player silently refetches `/results` for fresh URLs once, then shows a retry button. *Media deleted (`410`):* tab disabled with tooltip "Deleted, as you chose".
- **Responsive:** `xl` as drawn; `lg` moves the heatmap+coaching panel below the player in two columns; `md` and below: single column in this order: gauge, cards (2-col grid, swipeable row under `sm`), player, timeline (horizontally scrollable with larger touch markers ≥ 44 px), heatmap, coaching, accordion.

### 6.6 Progress (`/progress`)
**Purpose:** show improvement over time and history. **FRs:** FR29, FR33; stretch FR37 streak badges shown only if 3D is built.

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ NAV                                                                        │
│ Your progress                         Routine [All ▾]  Range [Last 30 d ▾] │
├──────────┬──────────┬──────────┬──────────────────────────────────────────┤
│ STREAK   │ SESSIONS │ BEST     │ WEAKEST JOINT (recent)                   │
│ 🔥 3 days │ 10       │ 81       │ Left elbow · avg 17° off                 │
├──────────┴──────────┴──────────┴──────────────────────────────────────────┤
│ OVERALL SCORE OVER TIME  (Recharts LineChart; points = sessions)           │
│  100┤                                                                      │
│   75┤        ●──●                       metric toggles: [Overall][Posture]  │
│   50┤   ●──●        ●                   [Sync][Movement][Rhythm][Balance]   │
│    0┴───────────────────────────                                            │
│  ▲ markers where difficulty or scoring version changed (not comparable)     │
├────────────────────────────────────────────────────────────────────────────┤
│ HISTORY  (table / cards)                                                   │
│ Date        Routine           Diff.   Overall  Status   Actions            │
│ 11 Dec 16:34 Hip-hop basics 01 Interm.  72      ✓ done   [Open] [PDF] [🗑] │
│ 10 Dec 20:10 Salsa footwork    Beginner —       ✕ failed (No person) [🗑]   │
│ …                          [ Load more ]                                   │
├────────────────────────────────────────────────────────────────────────────┤
│ [ Delete all my history ]  (confirm dialog; irreversible)                  │
└────────────────────────────────────────────────────────────────────────────┘
```
- **Components:** `StatTile`, `ProgressChart` (Recharts `LineChart`, custom tooltip, colour per metric from tokens, dashed line segments between sessions of different difficulty), `HistoryTable`, `ConfirmDialog`.
- **API:** `GET /progress/summary`, `GET /progress/timeseries`, `GET /analysis` (history), `DELETE /analysis/{id}`, `DELETE /progress/history`.
- **States:** *Loading:* tile and chart skeletons. *Empty (0 sessions):* illustration + "No sessions yet" + `[Analyse a dance]`; chart hidden. *One session:* chart shows a single point with text "Do one more session to see a trend". *Error:* `ErrorBanner` with retry. *Failed rows:* show the friendly message of the error code.
- **Responsive:** tiles 4→2→1 columns; the history table becomes stacked cards under `md`; chart height shrinks and legend moves below.
- **Accessibility:** the chart has a text summary and a "View data table" toggle; line colours are also distinguished by marker shapes.

### 6.7 Reference Library (`/library`)
**Purpose:** browse reference routines; admins manage them. **FRs:** FR3, FR31, NFR15 (attribution shown).

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ NAV                                                                        │
│ Reference library       [search…] [Style ▾] [Difficulty ▾]   [+ Add routine]│  ← button only for role=admin
├────────────────────────────────────────────────────────────────────────────┤
│ ┌───────────────┐ ┌───────────────┐ ┌───────────────┐ ┌───────────────┐   │
│ │ ▶ preview     │ │ ▶ preview     │ │ ▶ preview     │ │ processing…   │   │
│ │ Hip-hop       │ │ Salsa         │ │ Bollywood     │ │ (admin only)  │   │
│ │ basics 01     │ │ footwork 02   │ │ 01            │ │               │   │
│ │ hip-hop·96BPM │ │ salsa·92 BPM  │ │ ...           │ │               │   │
│ │ ● Beginner    │ │ ▲ Intermediate│ │ ■ Pro         │ │               │   │
│ │ ♪ has music   │ │ ♪ has music   │ │ no music      │ │               │   │
│ │ Source: self- │ │               │ │               │ │               │   │
│ │ recorded      │ │               │ │               │ │               │   │
│ │[Practise this]│ │[Practise this]│ │[Practise this]│ │ [Edit][Hide]  │   │
│ └───────────────┘ └───────────────┘ └───────────────┘ └───────────────┘   │
└────────────────────────────────────────────────────────────────────────────┘
Admin drawer "Add routine": video*, audio (optional), title*, style*, BPM,
difficulty*, source* (self-recorded / licensed / AIST++ / FineDance / other),
attribution (required for AIST++/FineDance), licence note, [Upload].
After upload: card shows "processing…" and polls GET /routines/{id} until ready.
```
- **API:** `GET /routines`, `GET /routines/{id}`, `/routines/{id}/preview`, admin `POST/PATCH/DELETE /admin/routines`.
- **States:** *Loading:* card skeletons. *Empty:* "No routines yet" (admin: "Add the first routine"). *Ingest failed (admin):* red card with message and `Retry`/`Delete`. *Error:* banner + retry. *Admin-only 403:* button simply not rendered; direct API call still returns 403.
- **Responsive:** 4→3→2→1 columns; the admin drawer becomes a full-screen sheet below `md`.
- **Accessibility:** preview videos do not autoplay; each card is one focusable group with a clear primary action.

### 6.8 Login and Profile (`/login`, `/profile`)
**FRs:** FR28, FR26, FR33, NFR11.

```text
LOGIN                                          PROFILE
┌───────────────────────────────────┐          ┌────────────────────────────────────┐
│ Welcome back                      │          │ Profile                            │
│ Email    [____________________]   │          │ Name [Asha____]  Time zone [IST ▾] │
│ Password [____________________] 👁 │          │ Default difficulty [Intermediate ▾]│
│ [ Log in ]                        │          │ PRIVACY                            │
│ ────────  or  ────────           │          │ [ ] Keep my videos by default (off)│
│ [ Continue as guest ] (if enabled)│          │ Change password  (registered only) │
│ New here? [Create account]        │          │ [ Save changes ]                   │
└───────────────────────────────────┘          │ DANGER ZONE                        │
Register tab: name, email, password,           │ [ Delete my history ] [ Delete my  │
timezone (auto-detected), password hint.       │   account and all data ]           │
                                               └────────────────────────────────────┘
```
- **API:** `POST /auth/register|login|guest`, `GET/PATCH/DELETE /auth/me`, `DELETE /progress/history`.
- **States:** *Submitting:* button spinner and disabled form. *Errors:* `INVALID_CREDENTIALS`, `EMAIL_TAKEN`, `VALIDATION_ERROR` shown inline per field with `aria-describedby`; `RATE_LIMITED` shows a wait message. *Session expiry:* any `401 UNAUTHENTICATED` redirects to `/login?next=...` with "Your session expired". *Guest:* a banner "Guest data is deleted after 7 days. Create an account to keep your history" (number from config).
- **Responsive:** single centred card, full-width controls under `sm`.
- **Token storage:** the access token is kept **in memory plus `sessionStorage`** (cleared when the tab closes). It is not put in `localStorage`. Trade-off: reload keeps the login within a tab, but another tab needs a login; chosen for simplicity (no refresh-token endpoint in v1). A stolen token would work until expiry because there is no server-side revocation list; acceptable for a local mini project, noted in Known Issues.

### 6.9 Cross-screen rules (checked by `UI-04`)
Every screen that loads data defines **loading** (skeleton, not blank), **empty** (explains and offers the next action), and **error** (message + hint from the API + retry) states. Every destructive action uses a confirm dialog that states what is deleted. Every form field has a visible label and inline error text. All icons that carry meaning have text alternatives.

---
## 7. Consistency Check and Traceability Matrix

### 7.1 Design consistency findings (issues found while cross-checking, and how each was resolved)
| # | Finding | Resolution |
|---|---|---|
| C1 | **FR30** left open whether the PDF may embed frames. | Never embeds frames or raster images; vector charts and stick-figure drawings only (N6, D10, test `UT-PDF-01`). |
| C2 | Spec Section 5 and Phase 1 require a ghost overlay "on the learner video", but privacy rule says video is deleted after analysis. | Two overlay renders: `ghost_overlay` on a dark canvas (always, no camera pixels) and `ghost_on_video` (only when `retain_video=true`, deleted with the video). |
| C3 | **FR3** (select a routine) is 3A, but **FR31/FR32** (admin upload, folder script) are 3C: nothing would exist to select in 3A. | The *core ingest function* (`RoutineService.ingest` / `build_reference_library.py` single-file mode) is built in 3A; admin HTTP upload and folder-walk/metadata file are completed in 3C. Marked in the matrix. |
| C4 | **FR8** (low-light *warning*, Should) and **FR27** (low-light *failure*, Must) looked contradictory. | One rule with two outcomes: warn if tracking succeeds, fail if both dark **and** under-detected (Section 5.7, N2). Failure ships in 3A; the warning path in 3B. |
| C5 | **FR17** is listed as 3A and 3B. | 3A: overall = posture only (weights renormalised over available metrics, same code path as "rhythm unavailable"); 3B: all five. No special-casing needed. |
| C6 | **FR23** lists 3B/3C: coaching panel needs feedback (3C). | Results page ships in 3B with `coaching = null` placeholder panel ("coaching arrives in 3C"); panel is wired in 3C. The API contract is already final, so the frontend does not change shape. |
| C7 | **FR5/FR15** vs rhythm with no audio: exact behaviour undefined. | Defined: `metric_scores` row with `available=0`, `score NULL`, `weight 0`, `reason_code`; other weights renormalised; UI shows "Not available". |
| C8 | `<video>` elements cannot send `Authorization` headers, so JWT-only media endpoints would not play. | Short-lived signed media URLs (`?st=`), generated in the results response (N3/N5). |
| C9 | Upload filename is user-controlled. | Never stored or used in paths; server-generated names; safe-join (NFR11, `SEC-01`). |
| C10 | Delete semantics for **FR33** with `ON DELETE CASCADE` cannot remove files. | `StorageService` deletes files first, then rows; test `IT-DEL-01` checks both. |
| C11 | Routine deletion would orphan history. | FK `RESTRICT`; service deactivates instead of deleting when sessions exist. |
| C12 | **FR35–FR37** are stretch and have no clear API. | Reserved `R1`, `R2`; FR36 is an offline script with no endpoint (stated). They are not counted as "missing". |
| C13 | Time reference ambiguity (learner video vs. trimmed/resampled sequence). | All API times are ms on the **original learner video**; trimming offsets are stored in `analysis.json` and applied before output (B5, `UT-TRIM-01`). |
| C14 | Result-video retention was open in Phase 1. | Skeleton-only videos kept until the session is deleted; real-pixel renders only with opt-in (B8). |

### 7.2 Test catalogue (every ID used in the matrix)
All tests are *planned*; none exist or have been run. Pass/fail figures will be reported in Phase 3 from real runs only.

| ID | Planned file / type | What it will check |
|---|---|---|
| UT-ANG-01 | `tests/unit/test_skeleton_angles.py` | Joint-angle maths: straight limb = 180°, right angle = 90°, zero-length segment handled without NaN. |
| UT-NORM-01 | `test_preprocess_normalise.py` | Translated and scaled copies of one pose normalise to the same pose within tolerance. |
| UT-NORM-02 | same | `mirror_lr` swaps left/right landmarks; applying twice returns the original. |
| UT-SMOOTH-01 | `test_preprocess_smooth.py` | Added jitter has lower variance after smoothing; step edges not destroyed beyond tolerance. |
| UT-GAP-01 | same | Short low-confidence gaps interpolated; long gaps stay flagged missing. |
| UT-RESAMP-01 | same | Output frame count equals `TARGET_FPS × duration` (± 1). |
| UT-TRIM-01 | same | Idle head/tail removed; offsets let timestamps map back to the original timeline. |
| UT-POSE-01 | `test_pose_extractor.py` | Output shape `frames × 33 × 4`; works with mocked landmarker and one tiny real fixture clip (marked integration). |
| UT-POSE-02 | same | No network socket opened during extraction (sockets patched to raise). |
| UT-POSE-03 | same | Frames without a detection are flagged; detected ratio computed correctly. |
| UT-VAL-01 | `test_validation.py` | Unsupported container rejected by **content**, even with a `.mp4` extension. |
| UT-VAL-02 | same | Size guard stops a streamed upload once the limit is exceeded and removes the partial file. |
| UT-VAL-03 | same | Too short and too long detected from probe metadata. |
| UT-VAL-04 | same | Corrupt/zero-frame file → `VIDEO_UNREADABLE`. |
| UT-VAL-05 | same | Brightness (median luma) computed on a synthetic dark and bright clip. |
| UT-VAL-06 | same | Decision table: (dark, low detection) → `LOW_LIGHT` fail; (bright, low detection) → `NO_PERSON_DETECTED`; (dark, ok detection) → warning only. |
| UT-DTW-01 | `test_aligner.py` | Identical sequences: diagonal path, zero lag. |
| UT-DTW-02 | same | Shifted sequence: lag ≈ shift. |
| UT-DTW-03 | same | Time-stretched sequence: small normalised distance after alignment. |
| UT-DTW-04 | same | Path stays within the Sakoe–Chiba band; `band_hit_ratio` reported. |
| UT-DTW-05 | same | Exact banded DTW vs FastDTW on the same inputs: distances and **measured runtimes** recorded to a table (no assertion that either is faster). |
| UT-MET-POS-01 | `tests/unit/metrics/test_posture.py` | Identical pose ≈ top score; perturbing one joint lowers the score monotonically. |
| UT-MET-SYN-01 | `test_synchronization.py` | Time-shifted copy has lower lag component. |
| UT-MET-BODY-01 | `test_body_movement.py` | Identical high; mirrored or unrelated motion lower. |
| UT-MET-RHY-01 | `test_rhythm.py` | Synthetic beats and velocity peaks at known offsets give expected ordering of scores. |
| UT-MET-RHY-02 | same | No music → `available=false`, reason `NO_MUSIC`; remaining weights sum to 1. |
| UT-MET-BAL-01 | `test_balance.py` | Adding lateral hip oscillation lowers the score. |
| UT-MET-OVR-01 | `test_overall.py` | Default weights 25/20/20/15/20 sum to 1; weighted sum correct; renormalisation correct. |
| UT-MET-BND-01 | same | Randomised inputs (property test): every metric and overall within [0, 100]. |
| UT-MET-DIF-01 | `test_difficulty.py` | Each difficulty applies its thresholds; default is Intermediate. |
| UT-CFG-01 | `test_config.py` | Weights sum to 1, yellow < red for every difficulty, `requirements.txt` fully pinned. |
| UT-FB-01 | `test_feedback_ranker.py` | Injected elbow error is ranked top with timestamp near the injected time. |
| UT-FB-02 | `test_feedback_templates.py` | Sentence contains joint, deviation with unit, and `m:ss` time. |
| UT-FB-03 | `test_llm_client.py` | Outbound payload (mock transport) has exactly the allow-listed keys; no media/base64/ids/filenames. |
| UT-FB-04 | same | Timeout, invalid JSON, wrong numbers → template fallback, `llm_status='failed'`, session still done. |
| UT-FB-05 | same | No API key → LLM step skipped, `llm_status='not_configured'` or `'disabled'`, templates returned. |
| UT-VIS-01 | `test_renderer.py` | `side_by_side` file exists, decodes, expected frame count and size. |
| UT-VIS-02 | `test_draw.py` | Colour assigned by deviation thresholds: green/yellow/red on synthetic values. |
| UT-VIS-03 | `test_renderer.py` | Ghost skeleton follows the DTW path on a synthetic case; skeleton-only output contains only canvas and skeleton colours (no camera pixels). |
| UT-PDF-01 | `test_report_service.py` | PDF opens, contains scores and text, and has **zero image XObjects**. |
| UT-LIB-01 | `test_build_reference_library.py` | Script on a fixture folder creates routines, pose files and a metadata file. |
| UT-ARCH-01 | `test_architecture.py` | `dancecoach` never imports `app`; routers never import repositories directly. |
| IT-DB-01 | `integration/test_schema.py` | Schema DDL applies; bad rows (score 120, guest with email, failed without code, ...) rejected; cascade and restrict behave. |
| IT-META-01 | `test_meta.py` | `/meta` and `/meta/scoring` match configuration; weights sum to 1. |
| IT-AUTH-01 | `test_auth.py` | Register, login, `/auth/me` return expected shapes; password stored hashed. |
| IT-AUTH-02 | same | Missing, malformed, expired token → 401 `UNAUTHENTICATED`. |
| IT-AUTH-03 | same | Guest token works; disabled guest mode → 403. |
| IT-AUTH-04 | same | Learner calling admin routes → 403; accessing another user's session → 404. |
| IT-AUTH-05 | same | Profile patch (name, timezone, difficulty, retain default, password). |
| IT-UPL-01 | `test_upload.py` | Valid upload → 202 with session id; file in temp folder; row `queued`. |
| IT-UPL-02 | same | Unsupported format, too large, too short, too long → exact documented error JSON, nothing left on disk. |
| IT-UPL-03 | same | Unknown routine 404; missing consent 422; unavailable music option 422; inactive routine 409. |
| IT-UPL-04 | same | Second submit while one active → 429 with `Retry-After`. |
| IT-JOB-01 | `test_jobs.py` | Status moves queued → processing → done with non-decreasing progress and valid stages. |
| IT-JOB-02 | same | Clip with no person → failed, `NO_PERSON_DETECTED` payload exactly as spec; upload deleted. |
| IT-JOB-03 | same | Darkened clip → `LOW_LIGHT` failure or warning per decision table. |
| IT-JOB-04 | same | After success with `retain_video=false`, no learner video remains; `video_deleted_at` set. |
| IT-JOB-05 | same | After failure and after an injected exception, upload still deleted. |
| IT-JOB-06 | same | `retain_video=true`: file kept; N8 removes it and `ghost_on_video`; `410 MEDIA_DELETED`. |
| IT-JOB-07 | same | Restart recovery: `processing` → `failed/SERVER_RESTARTED`, `queued` re-enqueued, temp cleaned. |
| IT-RES-01 | `test_results.py` | Results schema complete; exactly 6 metric rows; scores in [0,100]; unavailable metric shape correct. |
| IT-RES-02 | same | Results while queued/processing → 409 `SESSION_NOT_READY`; failed → 409 `SESSION_FAILED` with error. |
| IT-RES-03 | same | `/data` arrays have equal lengths; `stride` works. |
| IT-MED-01 | `test_media.py` | Range requests return 206; signed token accepted only for its session and kind; expiry rejected; 404/410 cases. |
| IT-HIST-01 | `test_progress.py` | History pagination; summary; timeseries; streak across time zones. |
| IT-DEL-01 | `test_delete.py` | Session delete removes rows and files; processing session → 409. |
| IT-DEL-02 | same | `DELETE /progress/history` and `DELETE /auth/me` remove everything for that user only. |
| IT-LIB-01 | `test_routines.py` | List/filter/detail; inactive and not-ready hidden from non-admin. |
| IT-LIB-02 | same | Admin upload → processing → ready with pose file and (if audio) beats. |
| IT-LIB-03 | same | Learner upload → 403; delete with sessions → deactivated, not deleted. |
| IT-PDF-01 | `test_report_endpoint.py` | `report.pdf` returns a PDF for owner; 409 before done; filename has no personal data. |
| IT-HLTH-01 | `test_health.py` | `/health` ok; `/health/ready` 503 when the model file is missing. |
| NET-01 | `integration/test_no_network.py` | Whole analysis job completes with all non-loopback sockets blocked (LLM disabled). |
| SAN-01 | `sanity/test_identical.py` | Same clip as learner and reference: report every metric and overall (expectation: close to 100; value reported, not assumed). |
| SAN-02 | `sanity/test_timestretch.py` | Time-stretched copy: score after DTW still high compared with unaligned comparison (both reported). |
| SAN-03 | `sanity/test_mirrored.py` | Mirrored move scores clearly lower; `MIRRORED_SUSPECTED` warning raised. |
| SAN-04 | `sanity/test_different_move.py` | Clearly different move scores clearly lower. |
| SAN-05 | `sanity/test_determinism.py` | Repeating a run on the same input gives identical scores (NFR8). |
| ROB-01 | `robustness/test_low_light.py` | Darkened copies at several levels: detection rate, warning/error, scores reported. |
| ROB-02 | `test_occlusion.py` | Box overlay on part of the body: detection/confidence and warnings reported. |
| ROB-03 | `test_distance.py` | Cropped/padded/resized copies simulate camera distance: score change reported. |
| ROB-04 | `test_body_size.py` | Scaled-proportion simulation (and real clips if available, stating limits). |
| PERF-01 | `perf/test_benchmark.py` + `scripts/benchmark.py` | FPS and seconds per minute of video, CPU model and OS recorded; laptop numbers labelled separately from box numbers. |
| SEC-01 | `security/test_paths.py` | Malicious filenames and `../` never reach the filesystem; safe-join rejects escapes. |
| SEC-02 | `test_upload_spoof.py` | Executable or text file renamed `.mp4` rejected by content. |
| SEC-03 | `test_jwt.py` | Tampered token, `alg=none`, wrong secret, expired token all rejected; default secret refused in `jwt` mode. |
| LIC-01 | `scripts/check_no_dataset_files.py` (run in CI) | No AIST++/FineDance raw files or `private/` content in the repository tree. |
| WIN-01 | manual checklist in README | Fresh Windows setup following the README commands succeeds (NFR7). |
| TST-ML-01 | `scripts/train_style_classifier.py` (3D) | Training/eval run produces a confusion matrix from a real run. |
| UI-01 | manual / Playwright (optional) | Analyse flow: pick routine, upload, options, submit, see progress. |
| UI-02 | same | Results page renders gauge, five cards, player, timeline, heatmap, coaching, PDF button. |
| UI-03 | same | Clicking a timeline marker seeks the video and highlights the feedback row. |
| UI-04 | same | Every page has loading, empty and error states; error codes map to the right message and tip. |
| UI-05 | same | Contrast check on built pages (axe or similar) and keyboard-only walk-through. |
| UI-06 | same | Layouts at 360, 768, 1024, 1440 px widths. |
| UI-07 | same | "How scores are computed" text equals the README formulas. |
| UI-08 | same | Slow-motion loop plays the selected segment at the chosen speed. |
| UI-09 | same | Progress page: stats, chart, history; empty and single-session states. |
| UI-10 | same | Library browse; admin upload; non-admin has no add button. |
| UI-11 | same | Login/register/guest; profile edit; delete history and account with confirmation. |
| UI-12 | same | PDF download works from Results. |
| UI-13 | same | Landing page content, CTA links, tips use live limits. |
| UI-14 | same (3D) | Webcam mode shows live skeleton and running score. |
| UI-16 | same (3D) | Badges/streak display and voice feedback toggle. |

### 7.3 Traceability matrix: every FR → phase, module(s), endpoint(s), UI screen, test(s)
Module paths are relative to `backend/` (`dancecoach/…` = pipeline package, `app/…` = web app). Endpoint IDs refer to the index in Section 5.3. "—" means the requirement is internal by nature (no endpoint or no screen), which is stated rather than hidden.

| FR | Requirement (short) | Phase | Backend / pipeline module(s) | API endpoint(s) | UI screen | Test ID(s) |
|---|---|---|---|---|---|---|
| FR1 | Upload learner video | 3A | `app/api/v1/analysis.py`, `app/services/analysis_service.py`, `app/services/storage_service.py` | N1 | Analyse | IT-UPL-01, UI-01 |
| FR2 | Validate format, size, decodability, duration | 3A | `dancecoach/validation.py`, `app/services/analysis_service.py`, `app/core/errors.py` | N1, M1 | Analyse | UT-VAL-01, UT-VAL-02, UT-VAL-03, UT-VAL-04, IT-UPL-02 |
| FR3 | Select reference routine | 3A (ingest core) | `app/services/routine_service.py`, `app/repositories/routine_repository.py`, `scripts/build_reference_library.py` | L1, L2, N1 | Analyse, Library | IT-LIB-01, IT-UPL-03 |
| FR4 | Choose difficulty | 3B | `dancecoach/config.py`, `dancecoach/metrics/*` | N1, M2 | Analyse, Results | UT-MET-DIF-01, UT-CFG-01, IT-META-01 |
| FR5 | Optional music; no music → rhythm n/a | 3B | `dancecoach/audio.py`, `dancecoach/metrics/rhythm.py`, `app/services/analysis_service.py` | N1, L2 | Analyse | UT-MET-RHY-02, IT-UPL-03 |
| FR6 | Extract 33 landmarks locally | 3A | `dancecoach/pose_extractor.py` | — (job in N1; derived data via N4) | — (progress on Analyse) | UT-POSE-01, UT-POSE-02, NET-01 |
| FR7 | Detect no person / mostly undetected | 3A | `dancecoach/validation.py`, `dancecoach/pose_extractor.py`, `app/workers/analysis_worker.py` | N2 (error payload) | Analyse (error state) | UT-POSE-03, UT-VAL-06, IT-JOB-02 |
| FR8 | Low light / low visibility warning | 3B (failure path 3A) | `dancecoach/validation.py`, `app/workers/analysis_worker.py`, `session_warnings` table | N2, N3 (`warnings`) | Results (warning banner), Analyse | UT-VAL-05, UT-VAL-06, ROB-01, IT-JOB-03 |
| FR9 | Normalise: hip centre, torso scale | 3A | `dancecoach/preprocess.py` | — | — | UT-NORM-01, UT-NORM-02 |
| FR10 | Smooth, gap-fill, resample to fixed FPS | 3A | `dancecoach/preprocess.py` | — | — | UT-SMOOTH-01, UT-GAP-01, UT-RESAMP-01, UT-TRIM-01 |
| FR11 | DTW alignment, path, distance, lag | 3B | `dancecoach/aligner.py` | N4 (`lag_ms`) | Results (timeline strip) | UT-DTW-01, UT-DTW-02, UT-DTW-03, UT-DTW-04, UT-DTW-05, IT-RES-03 |
| FR12 | Posture score | 3A | `dancecoach/metrics/posture.py`, `dancecoach/skeleton.py` | N3 | Results (metric card) | UT-ANG-01, UT-MET-POS-01, SAN-01 |
| FR13 | Synchronization score | 3B | `dancecoach/metrics/synchronization.py`, `dancecoach/aligner.py` | N3 | Results | UT-MET-SYN-01, SAN-02 |
| FR14 | Body-movement score | 3B | `dancecoach/metrics/body_movement.py` | N3 | Results | UT-MET-BODY-01, SAN-03, SAN-04 |
| FR15 | Rhythm score vs librosa beats | 3B | `dancecoach/audio.py`, `dancecoach/metrics/rhythm.py` | N3, N4 (`beats_ms`) | Results | UT-MET-RHY-01, UT-MET-RHY-02 |
| FR16 | Balance score | 3B | `dancecoach/metrics/balance.py` | N3 | Results | UT-MET-BAL-01 |
| FR17 | Overall = weighted sum, clipped 0–100 | 3A (posture only), 3B (all five) | `dancecoach/metrics/overall.py`, `dancecoach/config.py` | N3, M2 | Results (gauge) | UT-MET-OVR-01, UT-MET-BND-01, IT-RES-01, IT-DB-01 |
| FR18 | Rank worst joints and times, specific text | 3C | `dancecoach/feedback/ranker.py`, `dancecoach/feedback/templates.py` | N3 (`timeline`, `coaching`) | Results (coaching panel, timeline) | UT-FB-01, UT-FB-02 |
| FR19 | Optional LLM rewrite, numbers only | 3C | `dancecoach/feedback/llm_client.py` | N3 (`coaching.text_source`), M1 (`llm_enabled`), outbound contract 5.11 | Results (badge) | UT-FB-03, UT-FB-04 |
| FR20 | Offline template feedback | 3C | `dancecoach/feedback/templates.py` | N3 | Results | UT-FB-04, UT-FB-05 |
| FR21 | Side-by-side skeleton video | 3A | `dancecoach/visualize/renderer.py`, `dancecoach/visualize/draw.py` | N5 (`side_by_side`) | Results (player tab) | UT-VIS-01, IT-MED-01 |
| FR22 | Ghost overlay, DTW-aligned, R/Y/G colouring | 3B | `dancecoach/visualize/renderer.py`, `dancecoach/aligner.py` | N5 (`ghost_overlay`, `ghost_on_video`) | Results (player tab) | UT-VIS-02, UT-VIS-03, IT-MED-01 |
| FR23 | Results dashboard (gauge, cards, player, timeline, heatmap, coaching) | 3B (coaching panel 3C) | `app/services/analysis_service.py` (results view), `app/repositories/result_repository.py`; frontend `ScoreGauge`, `MetricCard`, `GhostPlayer`, `Timeline`, `BodyHeatmap`, `CoachingPanel` | N3, N4, N5 | Results | IT-RES-01, UI-02, UI-03 |
| FR24 | Slow-motion loop of a segment | 3B | frontend `GhostPlayer` + `Timeline` (client-side `playbackRate`) | N3 (segment times) | Results | UI-08 |
| FR25 | Background job with status polling | 3A | `app/workers/job_queue.py`, `app/workers/analysis_worker.py`, `app/repositories/session_repository.py` | N1, N2 | Analyse (progress stepper) | IT-JOB-01, IT-JOB-07, IT-RES-02, IT-UPL-04 |
| FR26 | Delete upload after analysis unless opted in | 3A | `app/services/storage_service.py`, `app/workers/analysis_worker.py` (`finally`) | N2 (`upload_deleted`), N8 | Analyse, Results, Profile | IT-JOB-04, IT-JOB-05, IT-JOB-06 |
| FR27 | Clear failure messages (5 cases) | 3A | `app/core/errors.py`, `dancecoach/validation.py`, `app/workers/analysis_worker.py` | N1 (sync errors), N2 (async errors) | Analyse (error banner + tip) | UT-VAL-01, UT-VAL-02, UT-VAL-03, IT-UPL-02, IT-JOB-02, IT-JOB-03, UI-04 |
| FR28 | Register, login, profile with JWT | 3C | `app/core/security.py`, `app/services/auth_service.py`, `app/api/v1/auth.py`, `app/repositories/user_repository.py` | A1, A2, A3, A4, A5 | Login, Profile | IT-AUTH-01, IT-AUTH-02, IT-AUTH-03, IT-AUTH-05, SEC-03, UI-11 |
| FR29 | Progress tracking and history | 3C | `app/services/progress_service.py`, `app/repositories/session_repository.py` | N9, P1, P2 | Progress | IT-HIST-01, UI-09 |
| FR30 | PDF report, no raw frames | 3C | `app/services/report_service.py` | N6 | Results (PDF button) | UT-PDF-01, IT-PDF-01, UI-12 |
| FR31 | Reference library list + admin upload | 3C | `app/services/routine_service.py`, `app/api/v1/admin_routines.py`, `app/api/v1/routines.py` | L1, L2, L3, L4, L5, L6 | Library | IT-LIB-01, IT-LIB-02, IT-LIB-03, IT-AUTH-04, UI-10 |
| FR32 | Script to build library from a folder | 3A (single file), 3C (folder + metadata) | `scripts/build_reference_library.py` (shares `RoutineService.ingest`) | — (CLI) | — | UT-LIB-01 |
| FR33 | User can delete stored sessions/data | 3C | `app/services/storage_service.py`, `app/repositories/session_repository.py`, `app/services/auth_service.py` | N7, N8, P3, A6 | Progress, Profile, Results | IT-DEL-01, IT-DEL-02, UI-11 |
| FR34 | Show formulas and weights in the UI | 3B | `app/api/v1/meta.py`, `dancecoach/config.py` | M2 | Results ("How scores are computed") | IT-META-01, UI-07 |
| FR35 | Stretch: real-time webcam mode | 3D | planned: `app/api/v1/live.py`, reuse of `pose_extractor` + `metrics` | R2 (reserved) | Analyse (webcam tab) | UI-14 |
| FR36 | Stretch: style classifier with confusion matrix | 3D | planned: `scripts/train_style_classifier.py` | — (offline script) | — | TST-ML-01 |
| FR37 | Stretch: badges, streaks, voice feedback | 3D | planned: `app/services/progress_service.py` extension, browser speech synthesis | R1 (reserved) | Progress, Results | UI-16 |

### 7.4 Non-functional requirements coverage
| NFR | Design element | Test(s) |
|---|---|---|
| NFR1 Privacy: local processing | Architecture 3.1 (only optional edge to Claude); allow-list payload 5.11; DFD 3.3 | NET-01, UT-FB-03, UT-POSE-02 |
| NFR2 Delete after analysis, also on failure | `finally` cleanup in `analysis_worker.py`; N8; sequence 3.4 | IT-JOB-04, IT-JOB-05, IT-JOB-07 |
| NFR3 Report CPU FPS and s per minute | `scripts/benchmark.py`; operational endpoints H1 `/health` and H2 `/health/ready` | PERF-01, IT-HLTH-01 |
| NFR4 Clear instructions and states | Section 6 (tips, loading/empty/error) | UI-04, UI-13 |
| NFR5 Accessibility | Section 6.1 tokens and non-colour encoding; heatmap table view | UI-05 |
| NFR6 Responsiveness | Breakpoints and layouts in Section 6 | UI-06 |
| NFR7 Windows portability | README Windows commands (3A); Docker Compose (3C) | WIN-01 |
| NFR8 Reproducibility | Pinned requirements, fixed seeds, `scoring_version` | UT-CFG-01, SAN-05 |
| NFR9 Maintainability | One module per stage; layering rule | UT-ARCH-01 |
| NFR10 Testability | Test catalogue 7.2; pytest; CI | the whole catalogue |
| NFR11 Security | Hashed passwords, JWT secret check, safe paths, content-based upload checks, admin routes | SEC-01, SEC-02, SEC-03, IT-AUTH-04 |
| NFR12 Robustness | Async error model; warnings table | ROB-01, ROB-02, ROB-03, ROB-04, IT-JOB-05 |
| NFR13 Explainability | M2 formulas, UI accordion, template sentences name joint, size and time | UI-07, UT-FB-02, IT-META-01 |
| NFR14 LLM failure tolerance | Fallback flow in 5.11 | UT-FB-04 |
| NFR15 Licence compliance | `ck_routines_attribution` constraint; `.gitignore`; library sources kept local | IT-DB-01, LIC-01 |
| NFR16 Store derived data, not raw video | Files derived from ids; skeleton-only videos; deletion after analysis | IT-JOB-04, IT-RES-01 |

### 7.5 Orphan check (mechanical)
A small throw-away script (kept outside the repository, because no application code exists yet) parsed this document and verified, from the text itself:
1. every `FR1`…`FR37` appears exactly once as a row in the matrix, and each row has non-empty phase, module, API, UI and test cells;
2. every test ID in the matrix exists in the test catalogue (7.2);
3. every endpoint ID in the matrix exists in the endpoint index (5.3);
4. every endpoint in the index is referenced by at least one FR row, or (for the operational endpoints H1, H2) by an NFR row, so there are no **orphan endpoints** either;
5. every test in the catalogue is referenced by at least one FR or NFR row.

**Result recorded in "What Was Built" below** (numbers come from that script's output, not from hand-counting).

---
## What Was Built (Phase 2 deliverables)
| Item | Count / status |
|---|---|
| Design document | `docs/phase2-design.md` (this file) |
| Mermaid diagrams | **11 blocks**: architecture (1), use case (1), DFD L0 (1), DFD L1 (1), sequence (1), class diagrams (3: pipeline, web/service/repository, SQLAlchemy models), ER (1), job state machine (1), UI screen map (1). All rendered with Mermaid CLI without errors; SVG + `.mmd` copies in `docs/diagrams/` |
| Database tables | **7** (`users`, `reference_routines`, `analysis_sessions`, `metric_scores`, `feedback`, `joint_stats`, `session_warnings`); DDL saved as `docs/diagrams/phase2_schema.sql` and **executed against SQLite 3.46.1** (all 7 tables created; sample inserts confirmed that bad rows are rejected by the CHECK/UNIQUE/FK rules and cascade/restrict work). This tests the DDL only, not the app. |
| REST endpoints | **28 core** (Auth 6, Meta 2, Library 6, Analysis 9, Progress 3, Health 2) **+ 2 reserved for 3D** (`GET /progress/badges`, `WS /live`) |
| Error codes | 30 catalogued (Section 5.2) |
| UI screens | 6 pages (Landing, Analyse, Results, Progress, Library, Login/Profile) with tokens, states and responsive rules; contrast ratios computed by script |
| Planned tests | 104 catalogued IDs (unit, integration, sanity, robustness, perf, security, licence, UI); **none written or run yet** |
| FR traceability | **37 / 37 FRs mapped** to phase, module(s), endpoint(s) or stated "—", UI screen or "—", and test ID(s); **0 orphan FRs**; 0 test IDs missing from the catalogue; 0 endpoints without an FR or NFR reference; 0 catalogue tests unreferenced (mechanical check, Section 7.5) |
| Private files updated | `private/decision.md` (D8–D13 appended), `private/flow.md` (Phase 2 flow appended) |

No application code was written.

## How to Review / Verify
1. **Open** `docs/phase2-design.md`. Check the section order: Goal, Assumptions, Plan, folder tree, 3 diagrams, 4 schema, 5 API, 6 UI, 7 traceability, closing.
2. **Render the Mermaid diagrams** (any one of):
   - **GitHub**: push or open the file on GitHub; blocks render in place.
   - **Mermaid Live**: copy a block's content (without the fences) into https://mermaid.live.
   - **VS Code**: install "Markdown Preview Mermaid Support" and open the preview.
   - **Windows command line (Mermaid CLI)**, from the project folder in PowerShell:
     ```powershell
     npm install -g @mermaid-js/mermaid-cli
     mmdc -i docs\phase2-design.md -o docs\diagrams\rendered.md
     ```
     (renders every block to an SVG and writes a copy of the markdown pointing to them). For a single diagram: `mmdc -i docs\diagrams\01-architecture.mmd -o out.svg`.
   - Pre-rendered files already exist in `docs/diagrams/` (`*.svg` and `*.mmd`).
3. **Check the schema yourself** (needs Python only, any OS, Windows PowerShell shown):
   ```powershell
   python -c "import sqlite3; c=sqlite3.connect(':memory:'); c.execute('PRAGMA foreign_keys=ON'); c.executescript(open('docs/diagrams/phase2_schema.sql').read()); print([r[0] for r in c.execute(\"select name from sqlite_master where type='table'\")])"
   ```
   Expected: a list of the 7 table names.
4. **Traceability**: in Section 7.3 confirm FR1…FR37 each have a row; pick 5 at random and follow the endpoint ID to Section 5.3 and the test ID to Section 7.2.
5. **Privacy review** (most important for the viva): read Section 5.7 (N5, N6) and 5.11, then `UT-PDF-01`, `UT-FB-03`, `NET-01`, `IT-JOB-04/05`.
6. **Honesty check**: search the file for numbers; every threshold should be tagged `PLACEHOLDER` or sit inside an "illustrative" JSON example. No measured results exist.

## Self-Review and Known Issues
**Things I am confident about:** diagrams parse; DDL executes and rejects bad rows in the sampled cases; traceability checked mechanically; layering and privacy rules are consistent across architecture, API, schema and tests.

**Things not verified or open (carry into Phase 3A):**
1. **`VERIFY` list:** SQLite JSON1 (`json_valid`) in the Windows Python build (it worked on the box's SQLite 3.46.1); H.264 encoding availability on Windows via the bundled ffmpeg (`imageio-ffmpeg`) with a WebM fallback; MediaPipe version and Python version pairing on Windows; exact structured-output mechanism of the Anthropic SDK version pinned in 3C; `argon2-cffi` install on Windows (bcrypt is the fallback).
2. **All thresholds are `PLACEHOLDER`:** brightness limits, detect-ratio limits, yellow/red angle thresholds per difficulty, DTW band width, metric score-mapping constants, severity bands for cards, loop padding, rate limits. Phase 3 tests calibrate them; until then they are not claims.
3. **Metric formulas are only specified at contract level** (inputs, outputs, bounds, tests). The exact mapping functions are fixed in 3A/3B with unit tests and documented in the README (spec Section 4 rule).
4. **Skeleton-only default videos** change the "ghost overlay on the learner video" experience unless the user opts to keep the video. This is a deliberate privacy trade-off (D9/D10); the alternative (always overlay on real frames) would keep derived video of the person.
5. **Single worker process + SQLite** limits throughput to one analysis at a time. Fine for a mini project; not a scalable design. `JobQueue` interface keeps Celery/RQ possible.
6. **JWT without server-side revocation** and tokens in `sessionStorage`: acceptable for a local demo, not for production. No refresh tokens in v1.
7. **Guest mode** creates real user rows that are purged after a TTL; a purge job is needed in 3C (listed, not designed in detail).
8. **Windows `ProcessPoolExecutor`** uses spawn: worker entry points must be importable and guarded. Risk R14 applies; test early in 3A on the ASUS laptop (box tests will not reveal Windows-only spawn issues).
9. **The use-case and DFD diagrams use flowchart notation** because Mermaid has no native types for them; examiners used to UML may prefer a drawn tool version for the final report.
10. **Phase 1 `VERIFY` items still open:** AIST++ annotation licence, Claude pricing/retention terms, madmom compatibility. Not needed until the features that use them.
11. **Pose model size choice** (`lite`, `full`, `heavy`; the files exist at the official storage URLs, checked by HTTP HEAD on the box) is not decided: measure speed vs. detection on the laptop in 3A and record the choice.
12. **Time zone for streaks** is per-user; edge cases around DST are not designed beyond using IANA zones.
13. **Frontend language:** plain JavaScript chosen; if Shreesh prefers TypeScript, only the `frontend/` section changes.

**Say "continue" for the next phase** (Shreesh has instructed that phases run on without waiting; Phase 3A follows).
