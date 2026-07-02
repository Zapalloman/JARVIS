"""CLI entry points for the host-client.

    jarvis-host    — start the voice loop.
    jarvis-enroll  — record a voiceprint and store it encrypted.

Both commands load the full Orchestrator stack from JARVIS_MASTER_KEY +
config/providers.yaml + config/router.yaml, mirroring the pattern in
``jarvis_core.cli``.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from collections.abc import Awaitable
from pathlib import Path
from typing import Annotated, Any

import typer
from dotenv import dotenv_values
from jarvis_core.config import ENV_FILE, REPO_ROOT, get_settings
from jarvis_core.llm.base import LLMProvider, LLMProviderError
from jarvis_core.llm.registry import ProviderRegistry, load_registry
from jarvis_core.memory.crypto import MemoryCipher
from jarvis_core.memory.db import init_db, make_engine, make_sessionmaker
from jarvis_core.memory.manager import MemoryManager
from jarvis_core.memory.vector import LanceVectorStore, StubEmbedder
from jarvis_core.orchestrator import Orchestrator, make_memory_audit_sink
from jarvis_core.redact.redactor import Redactor
from jarvis_core.router.classifier import Classifier
from jarvis_core.router.loader import load_router_config
from jarvis_core.router.policy import RoutingMatrix
from jarvis_core.router.router import Router
from jarvis_core.speaker.speechbrain import SpeechBrainVerifier
from jarvis_core.stt.base import STTEngine
from jarvis_core.stt.parakeet import make_parakeet_stt
from jarvis_core.stt.whisper import WhisperSTTEngine
from jarvis_core.tools.base import ConfirmationProvider, Tool, ToolContext
from jarvis_core.tools.builtins import GetTimeTool, RecallTool
from jarvis_core.tools.dispatcher import ToolDispatcher
from jarvis_core.tts.piper import PiperTTSEngine
from jarvis_core.wakeword.openwakeword import OpenWakeWordDetector
from pydantic import BaseModel

from .capture import MicCapture
from .config import HostConfig, get_host_config
from .loop import VoiceLoop
from .player import AudioPlayer
from .turn_detector import SmartTurnV3, make_smart_turn
from .vad import SileroVAD, make_silero_vad

log = logging.getLogger(__name__)

# Fire-and-forget background tasks (e.g. detector prewarm) parked here so they
# aren't garbage-collected mid-flight; they self-remove when done.
_background_tasks: set[asyncio.Task[None]] = set()

_host_app = typer.Typer(name="jarvis-host", add_completion=False, no_args_is_help=False)


def _pick_ambient_provider(registry: ProviderRegistry, matrix: RoutingMatrix) -> LLMProvider:
    """Return the first local provider from the trivial/personal-sensitive chain.

    Ambient queries are cheap (summaries, quick answers) and always
    personal-sensitive, so we prefer the local provider in that cell.
    Falls back to the classifier provider, which is local by convention.
    """
    chain = matrix.rules.get(("trivial", "personal-sensitive"), ())
    for name in chain:
        meta = matrix.providers.get(name)
        if meta and meta.is_local:
            return registry.get(name)
    return registry.get(matrix.classifier_provider)


_enroll_app = typer.Typer(name="jarvis-enroll", add_completion=False, no_args_is_help=False)


# ── shared wiring helpers ──────────────────────────────────────────────────────


def _build_env() -> dict[str, str]:
    merged = {k: v for k, v in dotenv_values(ENV_FILE).items() if v is not None}
    merged.update(os.environ)
    return merged


def _resolve_config(explicit: str | None, default_real: str, default_example: str) -> Path:
    if explicit:
        p = Path(explicit)
        return p if p.is_absolute() else (REPO_ROOT / p).resolve()
    real = REPO_ROOT / default_real
    return real if real.exists() else (REPO_ROOT / default_example)


async def _build_memory(master_key: str) -> tuple[MemoryManager, Awaitable[None]]:
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    engine = make_engine(settings.resolved_database_url())
    await init_db(engine)
    sm = make_sessionmaker(engine)
    cipher = MemoryCipher(master_key)
    vec = LanceVectorStore(settings.resolved_lancedb_path(), StubEmbedder(), cipher)
    manager = MemoryManager(sm, vec, cipher)

    async def _close() -> None:
        await engine.dispose()

    return manager, _close()


def _make_voice_confirm() -> ConfirmationProvider:
    """Confirmation provider for voice context: always deny sensitive tool calls.

    Voice commands are high-risk for accidental or injected execution.
    Tools with 'confirm' or 'dangerous' sensitivity are rejected unless
    explicitly wired to a safer UI in a future phase.
    """

    async def _confirm(tool: Tool[Any, Any], args: BaseModel, ctx: ToolContext) -> bool:
        del tool, args, ctx
        log.warning("Voice loop: sensitive tool call rejected (no confirmation UI yet)")
        return False

    return _confirm


def _build_dispatcher() -> ToolDispatcher:
    d = ToolDispatcher(confirmation_provider=_make_voice_confirm())
    d.register(GetTimeTool())
    d.register(RecallTool())
    return d


def _setup_ptt(key_name: str) -> asyncio.Queue[str]:
    """Register a pynput listener for the given key; return an event queue."""
    loop = asyncio.get_event_loop()
    ptt_events: asyncio.Queue[str] = asyncio.Queue()

    try:
        from pynput import keyboard

        target_key = _parse_pynput_key(key_name)

        def on_press(k: Any) -> None:
            if k == target_key:
                loop.call_soon_threadsafe(ptt_events.put_nowait, "press")

        def on_release(k: Any) -> None:
            if k == target_key:
                loop.call_soon_threadsafe(ptt_events.put_nowait, "release")

        listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        listener.daemon = True
        listener.start()
        log.info("PTT key: %r", key_name)
    except Exception:
        log.warning("pynput unavailable — PTT disabled")

    return ptt_events


def _parse_pynput_key(name: str) -> Any:
    """Convert a string like 'space' or 'f9' to a pynput Key or KeyCode."""
    from pynput import keyboard

    try:
        return keyboard.Key[name]
    except KeyError:
        return keyboard.KeyCode.from_char(name)


def _build_vad(host_cfg: HostConfig, data_dir: Path) -> SileroVAD | None:
    """Build the Silero VAD endpointer, or None to fall back to RMS.

    Returns None when VAD is disabled by config or the model/onnxruntime is
    unavailable — the voice loop then uses the RMS silence threshold.
    """
    if not host_cfg.vad_enabled:
        log.info("Silero VAD disabled (JARVIS_VAD_ENABLED=0) — RMS endpointing")
        return None
    model_path = host_cfg.vad_model_path or (data_dir / "vad_models" / "silero_vad.onnx")
    return make_silero_vad(model_path, sample_rate=host_cfg.sample_rate)


def _build_turn_detector(host_cfg: HostConfig, data_dir: Path) -> SmartTurnV3 | None:
    """Build the Smart Turn v3 semantic endpointer, or None to fall back.

    Returns None when the turn detector is disabled by config or the
    model/onnxruntime is unavailable — the voice loop then ends turns on the
    silence window alone.
    """
    if not host_cfg.turn_detector_enabled:
        log.info("Smart Turn disabled (JARVIS_TURN_DETECTOR_ENABLED=0) — silence-window endpoint")
        return None
    model_path = host_cfg.turn_model_path or (data_dir / "turn_models" / "smart-turn-v3.onnx")
    return make_smart_turn(model_path, sample_rate=host_cfg.sample_rate)


# ── jarvis-host ────────────────────────────────────────────────────────────────


@_host_app.callback(invoke_without_command=True)
def host_command(
    ctx: typer.Context,
    ptt: Annotated[
        bool,
        typer.Option("--ptt/--no-ptt", help="Enable push-to-talk instead of wake word."),
    ] = False,
    ambient: Annotated[
        bool,
        typer.Option("--ambient/--no-ambient", help="Enable ambient/meeting mode."),
    ] = False,
    config_providers: Annotated[
        str | None, typer.Option("--config-providers", help="Path to providers.yaml.")
    ] = None,
    config_router: Annotated[
        str | None, typer.Option("--config-router", help="Path to router.yaml.")
    ] = None,
    verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False,
) -> None:
    """Start the Jarvis voice loop on the host PC."""
    if ctx.invoked_subcommand is not None:
        return
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    code = asyncio.run(
        _run_host(
            ptt=ptt,
            ambient=ambient,
            config_providers=config_providers,
            config_router=config_router,
        )
    )
    raise typer.Exit(code)


async def _run_host(
    *,
    ptt: bool,
    ambient: bool,
    config_providers: str | None,
    config_router: str | None,
) -> int:
    settings = get_settings()
    if not settings.master_key:
        print(
            "[error] JARVIS_MASTER_KEY no definido — necesario para memoria y voiceprint.",
            file=sys.stderr,
        )
        return 2

    host_cfg = get_host_config()
    env = _build_env()
    providers_path = _resolve_config(
        config_providers, "config/providers.yaml", "config/providers.example.yaml"
    )
    router_path = _resolve_config(config_router, "config/router.yaml", "config/router.example.yaml")

    if not providers_path.exists():
        print(f"[error] providers config no encontrado: {providers_path}", file=sys.stderr)
        return 2
    if not router_path.exists():
        print(f"[error] router config no encontrado: {router_path}", file=sys.stderr)
        return 2

    try:
        registry: ProviderRegistry = load_registry(providers_path, env=env)
        matrix = load_router_config(router_path)
    except LLMProviderError as e:
        print(f"[error] config inválida: {e}", file=sys.stderr)
        return 2

    classifier_provider = registry.get(matrix.classifier_provider)
    classifier = Classifier(classifier_provider, model=matrix.classifier_model)
    memory, close_memory = await _build_memory(settings.master_key)
    audit_sink = make_memory_audit_sink(memory)
    router = Router(
        get_provider=registry.get,
        classifier=classifier,
        matrix=matrix,
        strict_local_for_personal=settings.strict_local_for_personal,
        audit_sink=audit_sink,
        redactor=Redactor(),
    )
    dispatcher = _build_dispatcher()
    orchestrator = Orchestrator(
        memory=memory,
        router=router,
        dispatcher=dispatcher,
        timezone=host_cfg.timezone,
    )
    # Build the browser-intent detector in the background so no user turn pays
    # its ~10-30s cold load — not even the first "hola" (KI-31).
    _prewarm_task = asyncio.create_task(orchestrator.prewarm())
    _background_tasks.add(_prewarm_task)
    _prewarm_task.add_done_callback(_background_tasks.discard)

    wakeword = OpenWakeWordDetector(
        model_name=settings.wakeword_model,
        threshold=settings.wakeword_threshold,
        inference_framework=settings.wakeword_inference_framework,
    )
    # STT: Parakeet-TDT (local sherpa-onnx, Fase B) when configured and present;
    # degrades to the faster-whisper default otherwise.
    stt: STTEngine
    parakeet = (
        make_parakeet_stt(
            settings.resolved_parakeet_model_dir(),
            provider=settings.parakeet_provider,
            num_threads=settings.parakeet_num_threads,
        )
        if settings.stt_backend == "parakeet"
        else None
    )
    if parakeet is not None:
        stt = parakeet

        # Load the ~620 MB encoder off the hot path so the first utterance
        # doesn't pay it; a failed load is retried by the first transcription.
        async def _prewarm_stt() -> None:
            try:
                await asyncio.to_thread(parakeet.load)
            except Exception:
                log.exception("Parakeet prewarm failed — first transcription will retry")

        _stt_prewarm = asyncio.create_task(_prewarm_stt())
        _background_tasks.add(_stt_prewarm)
        _stt_prewarm.add_done_callback(_background_tasks.discard)
    else:
        stt = WhisperSTTEngine(
            model_size=settings.stt_model_size,
            device=settings.stt_device,
            compute_type=settings.stt_compute_type,
        )
    tts = PiperTTSEngine(
        models_dir=settings.tts_models_dir,
        voice_es=settings.tts_voice_es,
        voice_en=settings.tts_voice_en,
    )
    verifier = SpeechBrainVerifier(
        model_dir=settings.speaker_model_dir,
        voiceprint_path=settings.speaker_voiceprint_path,
        master_key=settings.master_key,
        threshold=settings.speaker_threshold,
    )

    capture = MicCapture(
        device=host_cfg.mic_device,
        sample_rate=host_cfg.sample_rate,
        chunk_samples=host_cfg.chunk_samples,
    )
    player = AudioPlayer(device=host_cfg.speaker_device)

    vad = _build_vad(host_cfg, settings.data_dir)
    turn = _build_turn_detector(host_cfg, settings.data_dir)

    ptt_events: asyncio.Queue[str] | None = None
    if ptt:
        ptt_events = _setup_ptt(host_cfg.ptt_key)

    voice_loop = VoiceLoop(
        wakeword=wakeword,
        stt=stt,
        tts=tts,
        verifier=verifier,
        orchestrator=orchestrator,
        capture=capture,
        player=player,
        silence_threshold=host_cfg.silence_threshold,
        silence_seconds=host_cfg.silence_seconds,
        max_capture_seconds=host_cfg.max_capture_seconds,
        ptt_events=ptt_events,
        session_id=host_cfg.session_id,
        vad=vad,
        vad_speech_threshold=host_cfg.vad_speech_threshold,
        turn=turn,
        turn_completion_threshold=host_cfg.turn_completion_threshold,
        turn_eval_seconds=host_cfg.turn_eval_seconds,
        turn_max_silence_seconds=host_cfg.turn_max_silence_seconds,
    )

    # ── ambient mode setup ─────────────────────────────────────────────────────
    ambient_runner = None
    ambient_capture = None
    if ambient:
        from jarvis_core.ambient.session import AmbientSession
        from jarvis_core.ambient.triggers import AmbientTriggers

        from .ambient import AmbientCapture, AmbientRunner, Diarizer, TranscriptStream

        ambient_provider = _pick_ambient_provider(registry, matrix)
        ambient_session = AmbientSession(provider=ambient_provider)
        ambient_capture = AmbientCapture(mic_device=host_cfg.mic_device)
        diarizer = Diarizer(verifier=verifier)
        stream = TranscriptStream(
            capture=ambient_capture,
            stt=stt,
            diarizer=diarizer,
            sample_rate=host_cfg.sample_rate,
        )
        ambient_triggers = AmbientTriggers()

        async def _on_ambient_reply(text: str) -> None:
            try:
                wav = await tts.synthesize(text)
                await player.play(wav)
            except Exception:
                log.exception("Ambient on_reply: TTS/playback failed")

        ambient_runner = AmbientRunner(
            stream=stream,
            session=ambient_session,
            triggers=ambient_triggers,
            on_reply=_on_ambient_reply,
        )

    # ── startup message ────────────────────────────────────────────────────────
    msg = "Jarvis listo. Di 'hey Jarvis'…" if not ptt else "Jarvis listo. Mantén SPACE para hablar."
    if ambient:
        msg += " [modo ambient — Ctrl+Shift+A para resumen]"
    print(msg)

    try:
        async with capture:
            if ambient_runner is not None and ambient_capture is not None:
                async with ambient_capture:
                    await ambient_runner.start()
                    try:
                        await voice_loop.run()
                    finally:
                        await ambient_runner.stop()
            else:
                await voice_loop.run()
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\nJarvis detenido.")
    finally:
        await registry.aclose()
        await close_memory

    return 0


# ── jarvis-enroll ──────────────────────────────────────────────────────────────


@_enroll_app.callback(invoke_without_command=True)
def enroll_command(
    ctx: typer.Context,
    verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False,
) -> None:
    """Record a voiceprint and store it encrypted with JARVIS_MASTER_KEY."""
    if ctx.invoked_subcommand is not None:
        return
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    code = asyncio.run(_run_enroll())
    raise typer.Exit(code)


async def _run_enroll() -> int:
    settings = get_settings()
    if not settings.master_key:
        print(
            "[error] JARVIS_MASTER_KEY no definido — necesario para cifrar el voiceprint.",
            file=sys.stderr,
        )
        return 2

    host_cfg = get_host_config()
    verifier = SpeechBrainVerifier(
        model_dir=settings.speaker_model_dir,
        voiceprint_path=settings.speaker_voiceprint_path,
        master_key=settings.master_key,
        threshold=settings.speaker_threshold,
    )
    capture = MicCapture(
        device=host_cfg.mic_device,
        sample_rate=host_cfg.sample_rate,
        chunk_samples=host_cfg.chunk_samples,
    )

    duration = host_cfg.enroll_duration_seconds
    print(f"Grabando {duration:.0f} s de audio para el voiceprint…")
    print("Habla con naturalidad: cuenta, lee en voz alta, o describe tu día.")
    print("Presiona Ctrl+C para cancelar.\n")

    try:
        wav = await _record_seconds(capture, duration)
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\nEnrollment cancelado.")
        return 1

    print("Procesando embedding…")
    try:
        await verifier.enroll(wav)
    except Exception as e:
        print(f"[error] Enrollment fallido: {e}", file=sys.stderr)
        return 3

    print(f"✓ Voiceprint guardado en {settings.speaker_voiceprint_path}")
    return 0


async def _record_seconds(capture: MicCapture, duration: float) -> bytes:
    """Record ``duration`` seconds from the mic and return WAV bytes."""
    from .capture import pcm_to_wav

    chunks: list[bytes] = []
    chunk_dur = capture.chunk_samples / capture.sample_rate
    total_chunks = max(1, int(duration / chunk_dur))
    progress_step = max(1, total_chunks // 10)

    async with capture:
        for i in range(total_chunks):
            chunks.append(await capture.read_chunk())
            if (i + 1) % progress_step == 0:
                pct = (i + 1) * 100 // total_chunks
                print(f"  {pct}%…", end="\r", flush=True)

    print()
    return pcm_to_wav(b"".join(chunks), capture.sample_rate)


# ── entry points ──────────────────────────────────────────────────────────────


def host_main() -> None:
    _host_app()


def enroll_main() -> None:
    _enroll_app()
