"""Pydantic v2 request/response models (shapes from Phase 2 section 5)."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict


class DifficultyEnum(str, Enum):
    beginner = "beginner"
    intermediate = "intermediate"
    pro = "pro"


class ErrorObj(BaseModel):
    code: str
    status: int
    message: str
    hint: str = ""
    details: dict[str, Any] = {}
    request_id: str | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorObj


class Health(BaseModel):
    status: str
    version: str


class Ready(BaseModel):
    status: str
    checks: dict[str, Any]


class Limits(BaseModel):
    max_upload_mb: int
    min_duration_s: float
    max_duration_s: float
    max_music_mb: int | None = None


class Meta(BaseModel):
    app_version: str
    auth_mode: str
    guest_mode: bool
    llm_enabled: bool
    limits: Limits
    allowed_video_extensions: list[str]
    difficulties: list[str]
    default_difficulty: str
    pipeline_fps: float


class RoutineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    slug: str
    title: str
    style: str
    bpm: float | None
    difficulty: str
    duration_s: float | None
    has_video: bool
    has_audio: bool
    ingest_status: str
    is_active: bool
    source: str
    attribution: str | None
    description: str | None = None
    preview_url: str | None = None


class RoutineList(BaseModel):
    items: list[RoutineOut]
    page: int
    page_size: int
    total: int


class SubmitResponse(BaseModel):
    session_id: str
    status: str
    stage: str
    progress_pct: int
    status_url: str
    poll_after_ms: int


class StatusResponse(BaseModel):
    session_id: str
    status: str
    stage: str
    progress_pct: int
    created_at: str | None
    started_at: str | None
    finished_at: str | None
    stages: list[str]
    error: ErrorObj | None
    results_url: str | None
    poll_after_ms: int
    upload_deleted: bool


class MetricOut(BaseModel):
    key: str
    label: str
    score: float | None
    weight: float | None
    available: bool
    reason_code: str | None = None
    detail: dict[str, Any] | None = None


class ScoresOut(BaseModel):
    overall: dict[str, float | None]
    metrics: list[MetricOut]


class WarningOut(BaseModel):
    code: str
    message: str
    detail: dict[str, Any] | None


class HeatmapItem(BaseModel):
    joint: str
    mean_dev_deg: float
    max_dev_deg: float
    pct_yellow: float
    pct_red: float
    severity: str


class ResultsResponse(BaseModel):
    session: dict[str, Any]
    scores: ScoresOut
    warnings: list[WarningOut]
    timeline: list[dict] | None = None
    heatmap: list[HeatmapItem] | None = None
    joints: list[HeatmapItem]
    coaching: dict | None = None
    media: dict[str, dict[str, Any]]
    pdf_url: str | None = None
    disclaimer: str
    series: dict[str, Any] | None = None
    beats_s: list[float] = []
    velocity_peaks_s: list[float] = []
    alignment: dict[str, Any] | None = None
    mistakes: dict[str, Any] | None = None
    ai_insights: dict[str, Any] | None = None
