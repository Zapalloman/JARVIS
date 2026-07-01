"""Host-client runtime configuration."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# apps/host-client/src/jarvis_host/config.py → repo root is parents[4]
_REPO_ROOT = Path(__file__).resolve().parents[4]
_ENV_FILE = _REPO_ROOT / ".env"


class HostConfig(BaseSettings):
    """Settings specific to the host-client voice loop."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILE if _ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Audio I/O devices ─────────────────────────────────────────────
    mic_device: int | None = Field(
        default=None,
        validation_alias="JARVIS_MIC_DEVICE",
        description="sounddevice input device index. None = system default.",
    )
    speaker_device: int | None = Field(
        default=None,
        validation_alias="JARVIS_SPEAKER_DEVICE",
        description="sounddevice output device index. None = system default.",
    )

    # ── Capture parameters ────────────────────────────────────────────
    sample_rate: int = Field(
        default=16_000,
        validation_alias="JARVIS_SAMPLE_RATE",
        description="Mic sample rate in Hz. Must match wake-word model (16 kHz).",
    )
    chunk_samples: int = Field(
        default=1_280,
        validation_alias="JARVIS_CHUNK_SAMPLES",
        description="Audio chunk size in samples. 1280 @ 16 kHz = 80 ms (openWakeWord native).",
    )

    # ── Voice activity detection ──────────────────────────────────────
    silence_threshold: float = Field(
        default=0.01,
        validation_alias="JARVIS_SILENCE_THRESHOLD",
        description="RMS below which a chunk is considered silent (0.0-1.0).",
    )
    silence_seconds: float = Field(
        default=0.8,
        validation_alias="JARVIS_SILENCE_SECONDS",
        description=(
            "Seconds of sustained silence that ends an utterance. Lower = faster "
            "response but may cut off slow/pausing speakers; raise via env if it "
            "clips speech (KI-34: endpointing is the #1 voice-latency lever)."
        ),
    )
    max_capture_seconds: float = Field(
        default=30.0,
        validation_alias="JARVIS_MAX_CAPTURE_SECONDS",
        description="Hard limit on utterance capture duration.",
    )

    # ── Silero VAD (Fase C — turn-taking) ─────────────────────────────
    vad_enabled: bool = Field(
        default=True,
        validation_alias="JARVIS_VAD_ENABLED",
        description=(
            "Use Silero VAD (onnxruntime) for utterance endpointing instead of "
            "the fixed RMS threshold. Falls back to RMS automatically if the "
            "model or onnxruntime is missing."
        ),
    )
    vad_speech_threshold: float = Field(
        default=0.5,
        validation_alias="JARVIS_VAD_SPEECH_THRESHOLD",
        description=(
            "Silero speech probability (0.0-1.0) below which a chunk counts as "
            "silence. Silero's recommended default is 0.5; lower to hold the turn "
            "longer through soft speech, raise to cut faster."
        ),
    )
    vad_model_path: Path | None = Field(
        default=None,
        validation_alias="JARVIS_VAD_MODEL_PATH",
        description=("Path to silero_vad.onnx. None = <data_dir>/vad_models/silero_vad.onnx."),
    )

    # ── Smart Turn v3 — semantic end-of-turn (Fase C paso 2) ──────────
    turn_detector_enabled: bool = Field(
        default=True,
        validation_alias="JARVIS_TURN_DETECTOR_ENABLED",
        description=(
            "Layer Smart Turn v3 (onnxruntime) on top of the VAD to end turns "
            "when they're semantically complete instead of on a fixed silence "
            "window. Falls back automatically if the model or onnxruntime is "
            "missing."
        ),
    )
    turn_completion_threshold: float = Field(
        default=0.5,
        validation_alias="JARVIS_TURN_COMPLETION_THRESHOLD",
        description=(
            "P(turn complete) (0.0-1.0) at/above which Smart Turn ends the turn. "
            "The model's trained default is 0.5; raise to require more certainty "
            "before cutting (holds pauses longer), lower to cut sooner."
        ),
    )
    turn_eval_seconds: float = Field(
        default=0.25,
        validation_alias="JARVIS_TURN_EVAL_SECONDS",
        description=(
            "Candidate-silence duration before consulting Smart Turn — the "
            "earliest possible endpoint when the turn reads complete (lower = "
            "snappier, higher = fewer premature cuts)."
        ),
    )
    turn_max_silence_seconds: float = Field(
        default=3.0,
        validation_alias="JARVIS_TURN_MAX_SILENCE_SECONDS",
        description=(
            "Absolute cap on trailing silence while Smart Turn keeps judging the "
            "turn incomplete — safety net so a wrong verdict can't hold the mic "
            "open forever."
        ),
    )
    turn_model_path: Path | None = Field(
        default=None,
        validation_alias="JARVIS_TURN_MODEL_PATH",
        description=(
            "Path to the smart-turn-v3 .onnx model. None = "
            "<data_dir>/turn_models/smart-turn-v3.onnx."
        ),
    )

    # ── PTT ───────────────────────────────────────────────────────────
    ptt_key: str = Field(
        default="space",
        validation_alias="JARVIS_PTT_KEY",
        description="pynput key name for push-to-talk (e.g. 'space', 'f9').",
    )

    # ── STT ───────────────────────────────────────────────────────────
    stt_language: str | None = Field(
        default="es",
        validation_alias="JARVIS_STT_LANGUAGE",
        description=(
            "Forced STT language hint (ISO 639-1: 'es', 'en'). Default 'es'. "
            "Set to empty string for auto-detect (only useful for true bilingual "
            "switching; for short utterances auto-detect is unreliable)."
        ),
    )

    # ── Enrollment ────────────────────────────────────────────────────
    enroll_duration_seconds: float = Field(
        default=30.0,
        validation_alias="JARVIS_ENROLL_DURATION",
        description="Seconds of audio to record during voiceprint enrollment.",
    )

    # ── Session ───────────────────────────────────────────────────────
    session_id: str | None = Field(
        default=None,
        validation_alias="JARVIS_SESSION_ID",
        description="Resume a specific memory session. None = create new per run.",
    )
    timezone: str | None = Field(
        default=None,
        validation_alias="JARVIS_TIMEZONE",
        description="IANA timezone injected into the persona prompt (e.g. America/Santiago).",
    )


@lru_cache(maxsize=1)
def get_host_config() -> HostConfig:
    """Cached singleton host config."""
    return HostConfig()
