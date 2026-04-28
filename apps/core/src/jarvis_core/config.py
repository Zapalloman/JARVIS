"""Runtime configuration loaded from environment / .env at repo root."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# apps/core/src/jarvis_core/config.py -> repo root is parents[4]
REPO_ROOT = Path(__file__).resolve().parents[4]
ENV_FILE = REPO_ROOT / ".env"


class Settings(BaseSettings):
    """Top-level settings. All secrets and tunables come from .env."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Server ─────────────────────────────────────────────────────
    host: str = Field(default="127.0.0.1", validation_alias="JARVIS_HOST")
    port: int = Field(default=8765, validation_alias="JARVIS_PORT")
    log_level: str = Field(default="INFO", validation_alias="JARVIS_LOG_LEVEL")

    # ── Privacy gate ───────────────────────────────────────────────
    strict_local_for_personal: bool = Field(
        default=True,
        validation_alias="JARVIS_STRICT_LOCAL_FOR_PERSONAL",
        description="If True, block any cloud egress for personal-sensitive data.",
    )

    # ── Crypto / pairing ───────────────────────────────────────────
    master_key: str | None = Field(default=None, validation_alias="JARVIS_MASTER_KEY")
    device_pairing_secret: str | None = Field(
        default=None, validation_alias="JARVIS_DEVICE_PAIRING_SECRET"
    )

    # ── Local providers ────────────────────────────────────────────
    ollama_base_url: str = Field(
        default="http://localhost:11434", validation_alias="OLLAMA_BASE_URL"
    )

    # ── Cloud providers (optional) ─────────────────────────────────
    anthropic_api_key: str | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    openai_api_key: str | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    openrouter_api_key: str | None = Field(default=None, validation_alias="OPENROUTER_API_KEY")
    deepseek_api_key: str | None = Field(default=None, validation_alias="DEEPSEEK_API_KEY")
    nvidia_nim_api_key: str | None = Field(default=None, validation_alias="NVIDIA_NIM_API_KEY")
    google_api_key: str | None = Field(default=None, validation_alias="GOOGLE_API_KEY")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached singleton settings."""
    return Settings()
