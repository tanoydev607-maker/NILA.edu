"""Application settings loaded from environment / .env."""

from __future__ import annotations

import os
import platform
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NILAEDU_",
        env_file=str(_BACKEND_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    data_dir: Path = Field(default_factory=lambda: _BACKEND_DIR / "data")
    database_url: Optional[str] = None
    secret_key: str = "dev-insecure-change-me"
    cookie_secure: bool = False
    tts_engine: Literal["kokoro", "sapi", "silent"] = "kokoro"
    manim_timeout_s: int = 0
    render_resolution: str = "1280x720"
    fps: int = 30
    scene_font: str = ""
    log_level: str = "INFO"
    gemini_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("NILAEDU_GEMINI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"),
    )
    gemini_model: str = "gemini-3.1-flash-lite"

    @property
    def resolved_gemini_api_key(self) -> str:
        return (
            self.gemini_api_key.strip()
            or os.environ.get("GEMINI_API_KEY", "").strip()
            or os.environ.get("GOOGLE_API_KEY", "").strip()
        )

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        db_path = (self.data_dir / "nilaedu.db").resolve()
        return f"sqlite:///{db_path.as_posix()}"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def effective_scene_font(self) -> str:
        if self.scene_font.strip():
            return self.scene_font.strip()
        return "Segoe UI" if platform.system() == "Windows" else "DejaVu Sans"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
