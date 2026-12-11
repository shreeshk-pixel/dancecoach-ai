"""SQLAlchemy 2.0 models mapped onto the 7 Phase 2 tables (DDL in ``schema.sql``)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class User(Base):
    """Account or guest. In AUTH_MODE=off every request acts as the seeded demo guest."""

    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str | None] = mapped_column(String)
    display_name: Mapped[str] = mapped_column(String)
    password_hash: Mapped[str | None] = mapped_column(String)
    role: Mapped[str] = mapped_column(String, default="learner")
    is_guest: Mapped[int] = mapped_column(Integer, default=0)
    timezone: Mapped[str] = mapped_column(String, default="UTC")
    preferred_difficulty: Mapped[str] = mapped_column(String, default="intermediate")
    default_retain_video: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ReferenceRoutine(Base):
    """Professional/demo reference routine; pose data lives at data/references/<id>/pose.json."""

    __tablename__ = "reference_routines"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String)
    title: Mapped[str] = mapped_column(String)
    style: Mapped[str] = mapped_column(String)
    bpm: Mapped[float | None] = mapped_column(Float)
    difficulty: Mapped[str] = mapped_column(String)
    duration_s: Mapped[float | None] = mapped_column(Float)
    has_video: Mapped[int] = mapped_column(Integer, default=0)
    has_audio: Mapped[int] = mapped_column(Integer, default=0)
    ingest_status: Mapped[str] = mapped_column(String, default="processing")
    ingest_error_code: Mapped[str | None] = mapped_column(String)
    source: Mapped[str] = mapped_column(String, default="self_recorded")
    attribution: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[int] = mapped_column(Integer, default=1)
    description: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AnalysisSession(Base):
    """One analysis run: options, job status/progress, privacy audit (video_deleted_at), error."""

    __tablename__ = "analysis_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    routine_id: Mapped[int] = mapped_column(ForeignKey("reference_routines.id", ondelete="RESTRICT"))
    difficulty: Mapped[str] = mapped_column(String)
    music_source: Mapped[str] = mapped_column(String, default="none")
    retain_video: Mapped[int] = mapped_column(Integer, default=0)
    mirror: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String, default="queued")
    stage: Mapped[str] = mapped_column(String, default="queued")
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String)
    error_detail: Mapped[str | None] = mapped_column(Text)
    llm_status: Mapped[str] = mapped_column(String, default="disabled")
    scoring_version: Mapped[str] = mapped_column(String)
    video_duration_s: Mapped[float | None] = mapped_column(Float)
    video_size_bytes: Mapped[int | None] = mapped_column(Integer)
    video_deleted_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)

    routine: Mapped[ReferenceRoutine] = relationship(lazy="joined")
    metric_scores: Mapped[list[MetricScore]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
    joint_stats: Mapped[list[JointStat]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
    warnings: Mapped[list[SessionWarning]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
    feedback: Mapped[list[Feedback]] = relationship(cascade="all, delete-orphan", passive_deletes=True)


class MetricScore(Base):
    """One metric (or the overall) score row for a session."""

    __tablename__ = "metric_scores"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("analysis_sessions.id", ondelete="CASCADE"))
    metric: Mapped[str] = mapped_column(String)
    score: Mapped[float | None] = mapped_column(Float)
    weight: Mapped[float | None] = mapped_column(Float)
    available: Mapped[int] = mapped_column(Integer, default=1)
    reason_code: Mapped[str | None] = mapped_column(String)
    detail_json: Mapped[str | None] = mapped_column(Text)


class Feedback(Base):
    """Ranked feedback item (populated from Phase 3C)."""

    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("analysis_sessions.id", ondelete="CASCADE"))
    rank: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String)
    metric: Mapped[str | None] = mapped_column(String)
    joint: Mapped[str | None] = mapped_column(String)
    start_ms: Mapped[int | None] = mapped_column(Integer)
    end_ms: Mapped[int | None] = mapped_column(Integer)
    ref_start_ms: Mapped[int | None] = mapped_column(Integer)
    deviation: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String)
    severity: Mapped[str | None] = mapped_column(String)
    text_template: Mapped[str] = mapped_column(Text)
    text_coaching: Mapped[str | None] = mapped_column(Text)


class JointStat(Base):
    """Per-joint deviation summary for a session."""

    __tablename__ = "joint_stats"
    session_id: Mapped[str] = mapped_column(ForeignKey("analysis_sessions.id", ondelete="CASCADE"), primary_key=True)
    joint: Mapped[str] = mapped_column(String, primary_key=True)
    mean_dev: Mapped[float] = mapped_column(Float)
    max_dev: Mapped[float] = mapped_column(Float)
    pct_yellow: Mapped[float] = mapped_column(Float)
    pct_red: Mapped[float] = mapped_column(Float)


class SessionWarning(Base):
    """Non-fatal warning attached to a session."""

    __tablename__ = "session_warnings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("analysis_sessions.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String)
    detail_json: Mapped[str | None] = mapped_column(Text)
