"""Application context shared by routers and the worker (stored on ``app.state.ctx``)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from dancecoach.config import PreprocessConfig, ScoringConfig, normalise_weights
from dancecoach.pipeline import PipelineSettings

from .core.config import Settings
from .services.storage_service import StorageService


@dataclass
class AppContext:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    storage: StorageService
    extractor_factory: Callable[[], Any]
    queue: Any = None
    jwt_secret: str = ""
    llm_transport: Any = None  # tests inject httpx.MockTransport

    def llm_config(self):
        from dancecoach.feedback import LlmConfig

        s = self.settings
        return LlmConfig(enabled=s.enable_llm_feedback, api_key=s.anthropic_api_key or None, model=s.llm_model,
                         base_url=s.anthropic_base_url, timeout_s=s.llm_timeout_s)

    def pipeline_settings(self, weights: dict[str, float] | None = None) -> PipelineSettings:
        s = self.settings
        return PipelineSettings(
            preprocess=PreprocessConfig(target_fps=s.target_fps, visibility_threshold=s.visibility_threshold,
                                        max_gap_s=s.max_gap_s, savgol_window=s.savgol_window,
                                        savgol_polyorder=s.savgol_polyorder),
            scoring=ScoringConfig(weights=normalise_weights(weights), dtw_method=s.dtw_method),
            min_detect_ratio=s.min_detect_ratio, low_light_fail_luma=s.low_light_fail_luma,
            low_light_warn_luma=s.low_light_warn_luma, validation_sample_frames=s.validation_sample_frames,
            ffmpeg_path=s.ffmpeg_path,
        )
