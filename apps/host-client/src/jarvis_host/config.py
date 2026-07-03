"""Host-client runtime configuration."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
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
    # Prefer NAMES over indices: ALSA/sounddevice indices shift whenever a
    # device (dis)appears — e.g. plugging a USB headset renumbers everything
    # and a stale index points at an output-only device, crashing the voice
    # loop on start. A name substring ('pipewire', 'G733') survives that.
    mic_device: int | str | None = Field(
        default=None,
        validation_alias="JARVIS_MIC_DEVICE",
        description=(
            "sounddevice input device: name substring (recommended, e.g. "
            "'pipewire') or index. None = system default."
        ),
    )
    speaker_device: int | str | None = Field(
        default=None,
        validation_alias="JARVIS_SPEAKER_DEVICE",
        description=(
            "sounddevice output device: name substring (recommended, e.g. "
            "'pipewire') or index. None = system default."
        ),
    )

    @field_validator("mic_device", "speaker_device", mode="before")
    @classmethod
    def _coerce_device(cls, value: object) -> object:
        """Env values are strings: '' → None, '9' → 9, 'pipewire' → name."""
        if isinstance(value, str):
            name = value.strip()
            if not name:
                return None
            if name.isdigit():
                return int(name)
            return name
        return value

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
    vad_backend: str = Field(
        default="silero",
        validation_alias="JARVIS_VAD_BACKEND",
        description=(
            "Endpointing backend: 'silero' (speech probability, robust to soft "
            "speech and noise) or 'rms' (fixed energy threshold). Silero falls "
            "back to RMS automatically if the model is missing."
        ),
    )
    vad_speech_threshold: float = Field(
        default=0.5,
        validation_alias="JARVIS_VAD_SPEECH_THRESHOLD",
        description=(
            "Silero speech probability below which a chunk counts as silence "
            "(0.0-1.0). Lower = more sensitive to faint speech (turns take "
            "longer to close); higher = snappier endpointing."
        ),
    )
    vad_model_path: Path = Field(
        default=_REPO_ROOT / "data" / "vad_models" / "silero" / "silero_vad.onnx",
        validation_alias="JARVIS_VAD_MODEL_PATH",
        description="Path to the Silero VAD ONNX model (~2.3 MB, gitignored).",
    )
    turn_detector: str = Field(
        default="smart",
        validation_alias="JARVIS_TURN_DETECTOR",
        description=(
            "End-of-turn detector: 'smart' (Smart Turn v3 prosody model closes the "
            "turn after turn_probe_seconds of silence when it predicts the speaker "
            "is done) or 'off' (always wait the full silence_seconds)."
        ),
    )
    turn_probe_seconds: float = Field(
        default=0.24,
        validation_alias="JARVIS_TURN_PROBE_SECONDS",
        description=(
            "Silence duration that triggers the Smart Turn probe. Turns judged "
            "complete close here (fast path); otherwise capture continues until "
            "silence_seconds (fallback)."
        ),
    )
    turn_threshold: float = Field(
        default=0.5,
        validation_alias="JARVIS_TURN_THRESHOLD",
        description=(
            "Smart Turn probability above which the turn is considered complete "
            "(0.0-1.0). Raise if it cuts you off mid-thought; lower for snappier "
            "endpointing."
        ),
    )
    turn_min_audio: float = Field(
        default=1.5,
        validation_alias="JARVIS_TURN_MIN_AUDIO",
        description=(
            "Minimum captured-audio seconds before Smart Turn may close the turn "
            "early. The prosody model is noisy on short audio (gives P=0.9+ on "
            "0.5-1.0s utterances where the speaker hasn't finished) — this guard "
            "forces short utterances to wait the full silence_seconds fallback "
            "instead of being clipped. Set to 0 to disable the guard."
        ),
    )
    turn_model_path: Path = Field(
        default=_REPO_ROOT / "data" / "turn_models" / "smart-turn" / "smart-turn-v3.2-cpu.onnx",
        validation_alias="JARVIS_TURN_MODEL_PATH",
        description="Path to the Smart Turn v3 ONNX model (~8 MB, gitignored).",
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
