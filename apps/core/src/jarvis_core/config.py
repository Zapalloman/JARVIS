"""Runtime configuration loaded from environment / .env at repo root."""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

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
    consent_personal_cloud: bool = Field(
        default=False,
        validation_alias="JARVIS_CONSENT_PERSONAL_CLOUD",
        description=(
            "Pre-grant consent to route personal-sensitive data to the cloud "
            "(only relevant when strict-local is off). The clients also remember a "
            "one-time interactive grant on disk (see consent_state_path)."
        ),
    )
    consent_state_path: Path = Field(
        default=REPO_ROOT / "data" / "consent.json",
        validation_alias="JARVIS_CONSENT_STATE",
        description="Where a one-time interactive cloud-routing consent is remembered.",
    )

    # ── Crypto / pairing ───────────────────────────────────────────
    master_key: str | None = Field(default=None, validation_alias="JARVIS_MASTER_KEY")
    device_pairing_secret: str | None = Field(
        default=None, validation_alias="JARVIS_DEVICE_PAIRING_SECRET"
    )

    # ── Storage ────────────────────────────────────────────────────
    data_dir: Path = Field(
        default=REPO_ROOT / "data",
        validation_alias="JARVIS_DATA_DIR",
        description="Root for all on-disk runtime state (SQLite, LanceDB, etc.).",
    )
    database_url: str | None = Field(
        default=None,
        validation_alias="JARVIS_DATABASE_URL",
        description="Async SQLAlchemy URL. Defaults to sqlite+aiosqlite under data_dir.",
    )
    lancedb_path: Path | None = Field(
        default=None,
        validation_alias="JARVIS_LANCEDB_PATH",
        description="Directory for LanceDB. Defaults to data_dir/lancedb.",
    )

    history_recall_enabled: bool = Field(
        default=True,
        validation_alias="JARVIS_HISTORY_RECALL_ENABLED",
        description="Local semantic history. Disable for rollback; SQL history is retained.",
    )

    # ── Jev routing pilot (shadow only) ────────────────────────────
    jev_shadow_enabled: bool = Field(
        default=False,
        validation_alias="JARVIS_JEV_SHADOW",
        description=(
            "Log TypeSafe Jev routing decisions next to the current pipeline's, "
            "without acting on them. Sends only the redacted owner utterance."
        ),
    )
    jev_routing_enabled: bool = Field(
        default=False,
        validation_alias="JARVIS_JEV_ROUTING",
        description=(
            "Use TypeSafe Jev as the live browser-intent signal (falls back "
            "to the local kNN detector on error, timeout or low confidence). Sends only "
            "the redacted owner utterance and two booleans."
        ),
    )
    jev_min_confidence: float = Field(default=0.5, validation_alias="JARVIS_JEV_MIN_CONFIDENCE")
    typesafe_api_key: str | None = Field(default=None, validation_alias="TYPESAFE_API_KEY")
    jev_shadow_log: Path = Field(
        default=REPO_ROOT / "data" / "jev_shadow.jsonl",
        validation_alias="JARVIS_JEV_SHADOW_LOG",
    )

    # ── Speaker verification ───────────────────────────────────────
    speaker_model_dir: Path = Field(
        default=REPO_ROOT / "models" / "speechbrain",
        validation_alias="JARVIS_SPEAKER_MODEL_DIR",
        description="Directory where SpeechBrain ECAPA-TDNN model is cached.",
    )
    speaker_threshold: float = Field(
        default=0.75,
        validation_alias="JARVIS_SPEAKER_THRESHOLD",
        description="Cosine-similarity threshold for speaker acceptance (0.0-1.0).",
    )
    speaker_voiceprint_path: Path = Field(
        default=REPO_ROOT / "data" / "voiceprint.enc",
        validation_alias="JARVIS_SPEAKER_VOICEPRINT",
        description="Path to the encrypted voiceprint file.",
    )

    # ── Owner identity ─────────────────────────────────────────────
    owner_email: str | None = Field(
        default=None,
        validation_alias="JARVIS_OWNER_EMAIL",
        description=(
            "The owner's own email. Injected into the persona so requests like "
            '"envíame a mí mismo" resolve to a real address instead of a placeholder. '
            "Edit it in .env."
        ),
    )

    # ── Google integration (Calendar/Gmail/Drive) ─────────────────────
    google_credentials_path: Path = Field(
        default=REPO_ROOT / "secrets" / "google_credentials.json",
        validation_alias="JARVIS_GOOGLE_CREDENTIALS",
        description="OAuth client (desktop) credentials.json downloaded from Google Cloud.",
    )
    google_token_path: Path = Field(
        default=REPO_ROOT / "secrets" / "google_token.json",
        validation_alias="JARVIS_GOOGLE_TOKEN",
        description="Stored OAuth token (created by `jarvis google-auth`). Gitignored.",
    )

    # ── Wake word ─────────────────────────────────────────────────
    wakeword_model: str = Field(
        default="hey_jarvis_v0.1",
        validation_alias="JARVIS_WAKEWORD_MODEL",
        description="openWakeWord model name or path to .onnx/.tflite file.",
    )
    wakeword_threshold: float = Field(
        default=0.5,
        validation_alias="JARVIS_WAKEWORD_THRESHOLD",
        description="Detection confidence threshold (0.0-1.0).",
    )
    wakeword_inference_framework: str = Field(
        default="onnx",
        validation_alias="JARVIS_WAKEWORD_INFERENCE_FRAMEWORK",
        description="openWakeWord inference backend: 'onnx' or 'tflite'.",
    )

    # ── TTS ───────────────────────────────────────────────────────
    tts_models_dir: Path = Field(
        default=REPO_ROOT / "models" / "tts",
        validation_alias="JARVIS_TTS_MODELS_DIR",
        description="Directory containing Piper .onnx model files.",
    )
    tts_voice_es: str = Field(
        default="es_ES-davefx-medium",
        validation_alias="JARVIS_TTS_VOICE_ES",
        description="Piper voice name for Spanish (without .onnx extension).",
    )
    tts_voice_en: str = Field(
        default="en_US-lessac-medium",
        validation_alias="JARVIS_TTS_VOICE_EN",
        description="Piper voice name for English (without .onnx extension).",
    )

    # ── STT ───────────────────────────────────────────────────────
    stt_backend: str = Field(
        default="whisper",
        validation_alias="JARVIS_STT_BACKEND",
        description=(
            "STT backend: 'whisper' (local faster-whisper), 'groq' (Groq API) or "
            "'parakeet' (local Parakeet-TDT via sherpa-onnx — offline, D4-clean). "
            "'parakeet' falls back to groq/whisper when the model is missing."
        ),
    )
    stt_model_size: str = Field(
        default="small",
        validation_alias="JARVIS_STT_MODEL_SIZE",
        description="faster-whisper model size: tiny, base, small, medium, large-v3.",
    )
    stt_device: str = Field(
        default="cuda",
        validation_alias="JARVIS_STT_DEVICE",
        description="Compute device: cuda or cpu.",
    )
    stt_compute_type: str = Field(
        default="int8_float16",
        validation_alias="JARVIS_STT_COMPUTE_TYPE",
        description="CTranslate2 compute type. Use int8 for CPU-only.",
    )
    parakeet_model_dir: Path | None = Field(
        default=None,
        validation_alias="JARVIS_PARAKEET_MODEL_DIR",
        description=(
            "Directory with the sherpa-onnx Parakeet-TDT model files (encoder/"
            "decoder/joiner .onnx + tokens.txt). None = "
            "<data_dir>/stt_models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8."
        ),
    )
    parakeet_provider: str = Field(
        default="cpu",
        validation_alias="JARVIS_PARAKEET_PROVIDER",
        description=(
            "onnxruntime execution provider for Parakeet: 'cpu' or 'cuda' "
            "(cuda requires the CUDA build of sherpa-onnx)."
        ),
    )
    parakeet_num_threads: int = Field(
        default=2,
        validation_alias="JARVIS_PARAKEET_NUM_THREADS",
        description="CPU threads for sherpa-onnx inference (ignored on cuda).",
    )

    # ── Desktop observation (read-only, off by default) ───────────────
    desktop_enabled: bool = Field(
        default=False,
        validation_alias="JARVIS_DESKTOP_ENABLED",
        description="Offer desktop_observe (accessibility tree as text, no screenshots).",
    )
    desktop_driver: Path = Field(
        default=Path.home() / ".local/bin/cua-driver",
        validation_alias="JARVIS_DESKTOP_DRIVER",
        description="Cua Driver CLI (MIT). Its MCP server runs as `cua-driver mcp`.",
    )
    desktop_timeout_seconds: float = Field(
        default=20.0, ge=1.0, le=120.0, validation_alias="JARVIS_DESKTOP_TIMEOUT"
    )
    desktop_actions_enabled: bool = Field(
        default=False,
        validation_alias="JARVIS_DESKTOP_ACTIONS_ENABLED",
        description="Offer the desktop_* action tools (click, type, keys, windows, apps).",
    )
    desktop_autonomy: Literal["step", "autonomous"] = Field(
        default="step",
        validation_alias="JARVIS_DESKTOP_AUTONOMY",
        description=(
            "step: the owner confirms every desktop action. autonomous: normal actions "
            "run without asking; dangerous ones (send, delete, pay…) still ask."
        ),
    )
    desktop_max_steps: int = Field(
        default=30, ge=1, le=200, validation_alias="JARVIS_DESKTOP_MAX_STEPS"
    )

    # ── OS tools ──────────────────────────────────────────────────
    workspace: Path = Field(
        # Owner data lives outside the code repo (D10). The folder name is
        # hardcoded for now; making it user-chosen is a future roadmap item.
        default=Path.home() / "JarvisWorkspace",
        validation_alias="JARVIS_WORKSPACE",
        description="Root directory for shell/file tools. All tool I/O is sandboxed here.",
    )
    allowed_apps: str = Field(
        # NOTE: no "browser" alias — web navigation goes through the
        # browser_* tools (BrowserOS), never a raw desktop browser.
        default="terminal,files",
        validation_alias="JARVIS_ALLOWED_APPS",
        description="Comma-separated app aliases AppLaunchTool may launch.",
    )
    app_commands: str = Field(
        default="",
        validation_alias="JARVIS_APP_COMMANDS",
        description=(
            "JSON object mapping app alias -> argv list, extending/overriding "
            'AppLaunchTool defaults per host. Example: {"terminal": ["kitty"], '
            '"files": ["thunar"]}.'
        ),
    )

    # ── Knowledge / ingest ────────────────────────────────────────────
    embed_model: str = Field(
        default="all-MiniLM-L6-v2",
        validation_alias="JARVIS_EMBED_MODEL",
        description="sentence-transformers model for knowledge embeddings.",
    )
    chunk_size: int = Field(
        default=400,
        validation_alias="JARVIS_CHUNK_SIZE",
        description="Target characters per knowledge chunk.",
    )
    chunk_overlap: int = Field(
        default=80,
        validation_alias="JARVIS_CHUNK_OVERLAP",
        description="Overlap characters between consecutive chunks.",
    )

    # ── Local providers ────────────────────────────────────────────
    ollama_base_url: str = Field(
        default="http://localhost:11434", validation_alias="OLLAMA_BASE_URL"
    )

    # ── Cloud providers (optional) ─────────────────────────────────
    groq_api_key: str | None = Field(default=None, validation_alias="GROQ_API_KEY")
    anthropic_api_key: str | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    openai_api_key: str | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    openrouter_api_key: str | None = Field(default=None, validation_alias="OPENROUTER_API_KEY")
    # Jev routing through the OpenCode Go plan (same key as the chat providers).
    opencode_api_key: str | None = Field(default=None, validation_alias="OPENCODE_API_KEY")
    deepseek_api_key: str | None = Field(default=None, validation_alias="DEEPSEEK_API_KEY")
    nvidia_nim_api_key: str | None = Field(default=None, validation_alias="NVIDIA_NIM_API_KEY")
    google_api_key: str | None = Field(default=None, validation_alias="GOOGLE_API_KEY")

    timezone: str | None = Field(
        default=None,
        validation_alias="JARVIS_TIMEZONE",
        description=(
            "IANA timezone injected into the persona prompt (e.g. America/Santiago). "
            "Used by server mode; the TUI/host read their own config."
        ),
    )

    # ── Gateway / pairing (Phase 4.1) ──────────────────────────────
    gateway_orchestrator: bool = Field(
        default=True,
        validation_alias="JARVIS_GATEWAY_ORCHESTRATOR",
        description=(
            "Build the orchestrator inside the FastAPI server so remote nodes "
            "can chat over WS /v1/chat. Set to 0 for an STT/TTS-only server."
        ),
    )
    pairing_ttl_seconds: float = Field(
        default=300.0,
        validation_alias="JARVIS_PAIRING_TTL",
        description="Lifetime of a `jarvis pair` code before it expires (seconds).",
    )
    gateway_confirm_timeout: float = Field(
        default=120.0,
        validation_alias="JARVIS_GATEWAY_CONFIRM_TIMEOUT",
        description=(
            "How long a remote turn waits for the device to answer a tool "
            "confirmation before denying it (seconds). Sensitive tools fail closed."
        ),
    )

    # ── Prefetch (Fase D #1) ───────────────────────────────────────
    prefetch_providers: bool = Field(
        default=True,
        validation_alias="JARVIS_PREFETCH_PROVIDERS",
        description=(
            "Prefetch (warm) the LLM gateway connection at startup so the first "
            "user turn doesn't pay the TCP/TLS handshake + gateway cold-start. "
            "Best-effort; set to 0 to skip the startup probe."
        ),
    )
    prefetch_timeout: float = Field(
        default=10.0,
        validation_alias="JARVIS_PREFETCH_TIMEOUT",
        description="Per-provider health() timeout during startup prefetch (seconds).",
    )

    def resolved_database_url(self) -> str:
        """Default to a SQLite file under data_dir if not set."""
        if self.database_url:
            return self.database_url
        return f"sqlite+aiosqlite:///{(self.data_dir / 'jarvis.db').as_posix()}"

    def resolved_parakeet_model_dir(self) -> Path:
        """Default to the int8 sherpa-onnx export under data_dir if not set."""
        if self.parakeet_model_dir:
            return self.parakeet_model_dir
        return self.data_dir / "stt_models" / "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"

    def resolved_lancedb_path(self) -> Path:
        """Default to data_dir/lancedb if not set."""
        return self.lancedb_path or (self.data_dir / "lancedb")

    def parsed_app_commands(self) -> dict[str, list[str]]:
        """Parse JARVIS_APP_COMMANDS (JSON alias -> argv list) for AppLaunchTool.

        Malformed JSON or entries degrade to {} / are skipped with a warning —
        a bad .env line must not take the 24/7 service down.
        """
        raw = self.app_commands.strip()
        if not raw:
            return {}
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            logging.getLogger(__name__).warning(
                "JARVIS_APP_COMMANDS is not valid JSON — ignoring app command overrides"
            )
            return {}
        if not isinstance(data, dict):
            logging.getLogger(__name__).warning(
                "JARVIS_APP_COMMANDS must be a JSON object — ignoring app command overrides"
            )
            return {}
        parsed: dict[str, list[str]] = {}
        for alias, argv in data.items():
            if isinstance(argv, list) and argv and all(isinstance(part, str) for part in argv):
                parsed[alias.strip().lower()] = argv
            else:
                logging.getLogger(__name__).warning(
                    "JARVIS_APP_COMMANDS entry %r must map to a non-empty list "
                    "of strings — skipped",
                    alias,
                )
        return parsed


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached singleton settings."""
    return Settings()
