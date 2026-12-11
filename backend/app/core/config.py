"""Application settings loaded from environment / ``.env`` (pydantic-settings)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """All runtime configuration. Threshold values are PLACEHOLDER until calibrated."""

    model_config = SettingsConfigDict(env_file=(PROJECT_ROOT / ".env"), extra="ignore")

    app_version: str = "0.1.0"
    app_env: str = "development"
    auth_mode: str = Field("optional", pattern="^(off|optional|on|jwt)$")  # jwt == on
    jwt_secret: str = ""                 # empty -> random secret persisted in data/db/.jwt_secret (never committed)
    jwt_expires_min: int = 120
    media_token_expires_s: int = 900
    password_min_len: int = 10
    guest_mode: bool = True
    demo_admin_email: str = ""           # optional: seed an admin at startup when BOTH are set (no default secret)
    demo_admin_password: str = ""
    enable_llm_feedback: bool = False
    anthropic_api_key: str = ""
    llm_model: str = "claude-haiku-5-5"
    anthropic_base_url: str = "https://api.anthropic.com"
    llm_timeout_s: float = 20.0
    retain_reference_video: bool = False
    max_reference_duration_s: float = 300.0
    data_dir: Path = PROJECT_ROOT / "data"
    models_dir: Path = PROJECT_ROOT / "models"
    pose_model_variant: str = Field("lite", pattern="^(lite|full|heavy)$")
    pose_model_auto_download: bool = True
    database_url: str = ""

    max_upload_mb: int = 200
    min_duration_s: float = 3.0
    max_duration_s: float = 120.0
    allowed_video_extensions: list[str] = [".mp4", ".mov", ".avi", ".webm"]
    allowed_music_extensions: list[str] = [".mp3", ".wav", ".m4a", ".ogg"]
    max_music_mb: int = 30
    dtw_method: str = Field("exact", pattern="^(exact|fastdtw)$")

    target_fps: float = 15.0
    max_extract_fps: float = 30.0
    visibility_threshold: float = 0.5
    max_gap_s: float = 0.5
    savgol_window: int = 9
    savgol_polyorder: int = 2
    min_detect_ratio: float = 0.5
    low_light_fail_luma: float = 40.0
    low_light_warn_luma: float = 60.0
    validation_sample_frames: int = 30

    ffmpeg_path: str | None = None
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    log_level: str = "INFO"
    start_worker: bool = True

    @property
    def auth_active(self) -> bool:
        """True in optional/on/jwt modes (admin routes then need an admin token)."""
        return self.auth_mode != "off"

    @property
    def auth_required(self) -> bool:
        """True when every user endpoint needs a token (on/jwt)."""
        return self.auth_mode in ("on", "jwt")

    @property
    def llm_enabled(self) -> bool:
        return bool(self.enable_llm_feedback and self.anthropic_api_key)

    @property
    def db_url(self) -> str:
        """SQLAlchemy URL (defaults to data/db/dancecoach.sqlite3)."""
        return self.database_url or f"sqlite:///{(self.data_dir / 'db' / 'dancecoach.sqlite3').as_posix()}"

    @property
    def pose_model_path(self) -> Path:
        """Local path of the MediaPipe model file."""
        return self.models_dir / f"pose_landmarker_{self.pose_model_variant}.task"


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton (tests build their own Settings instead)."""
    return Settings()
