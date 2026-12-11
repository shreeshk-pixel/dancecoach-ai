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
    description        TEXT,
    created_by         INTEGER,
    created_at         TEXT    NOT NULL DEFAULT (datetime('now')),
    CONSTRAINT uq_routines_slug UNIQUE (slug),
    CONSTRAINT ck_routines_slug CHECK (slug GLOB '[a-z0-9]*' AND slug NOT GLOB '*[^a-z0-9-]*' AND length(slug) BETWEEN 1 AND 64),
    CONSTRAINT ck_routines_description_len CHECK (description IS NULL OR length(description) <= 1000),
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
