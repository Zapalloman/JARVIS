"""`jarvis "<text>"` — end-to-end CLI for one-shot turns.

Wires every piece built in 1.1-1.5 into a single Typer command:

    jarvis "qué hora es"

Pipeline (per `Orchestrator.process_text`):

  classify (router) → decide (router) → call LLM → maybe call tool →
  write turns + audit to memory → print.

Configuration:
  - `.env` at the repo root (loaded by `Settings`).
  - `config/providers.yaml` and `config/router.yaml` (or `*.example.yaml`
    as fallback so a fresh checkout still does *something*).
  - `--config-providers` / `--config-router` flags override.
  - `--session <id>` continues a previous session; otherwise a new one is
    created per invocation.
  - `--bridge` opts into the conversational-bridge dispatch (immediate
    fast reply + heavy result awaited and printed afterward).

The CLI registers the `get_time` and `recall` builtins on the dispatcher
so the persona prompt advertises them. LLM-driven tool calling is **not**
exercised in 1.6 — see `orchestrator.py` for the carry-over note.

Sensitive routes (cloud + personal-sensitive) prompt for consent on stdin
via the `cli_confirm` provider. Tool-level confirmations route through
the same provider.
"""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Awaitable
from pathlib import Path
from typing import Annotated, Any, TextIO

import typer
from dotenv import dotenv_values
from pydantic import BaseModel

from jarvis_core.config import ENV_FILE, REPO_ROOT, Settings, get_settings
from jarvis_core.llm.base import LLMProviderError
from jarvis_core.llm.registry import ProviderRegistry, load_registry
from jarvis_core.memory.embedder import make_embedder
from jarvis_core.memory.knowledge import KnowledgeStore
from jarvis_core.memory.manager import MemoryManager
from jarvis_core.orchestrator import Orchestrator, make_memory_audit_sink
from jarvis_core.redact.redactor import Redactor
from jarvis_core.router.loader import load_router_config
from jarvis_core.router.router import ConsentRequiredError, Router, RouterError
from jarvis_core.runtime import build_memory, make_classifier, make_jev_router, make_routing_shadow
from jarvis_core.tools.base import ConfirmationProvider, Tool, ToolContext
from jarvis_core.tools.builtins import (
    AppLaunchTool,
    BrowserClickTool,
    BrowserCloseTool,
    BrowserExtractTool,
    BrowserFillTool,
    BrowserOpenTool,
    BrowserScreenshotTool,
    BrowserSelectTool,
    BrowserSnapshotTool,
    CodeRunTool,
    CodingAgentStatusTool,
    CodingAgentTool,
    FileReadTool,
    FileWriteTool,
    GetTimeTool,
    KnowledgeSearchTool,
    ListCodingBackendsTool,
    RecallTool,
    ShellRunTool,
    WebFetchTool,
    WebSearchTool,
)
from jarvis_core.tools.builtins.desktop import DesktopObserveTool, desktop_server
from jarvis_core.tools.builtins.desktop_actions import build_desktop_action_tools
from jarvis_core.tools.builtins.desktop_state import GUARD
from jarvis_core.tools.dispatcher import ToolDispatcher
from jarvis_core.tools.session_consent import SessionConsentCache

app = typer.Typer(add_completion=False, no_args_is_help=True)


# ── CLI confirmation provider ──────────────────────────────────────────


def make_cli_confirm(
    *,
    stream_in: TextIO | None = None,
    stream_out: TextIO | None = None,
) -> ConfirmationProvider:
    """Build a `ConfirmationProvider` that prompts on stdin.

    Streams are injectable so tests can drive the prompt deterministically
    without monkey-patching `sys.stdin`. In normal use both default to the
    real stdio.
    """
    in_stream: TextIO = stream_in if stream_in is not None else sys.stdin
    out_stream: TextIO = stream_out if stream_out is not None else sys.stderr

    async def _confirm(tool: Tool[Any, Any], args: BaseModel, ctx: ToolContext) -> bool:
        # Initiator is already gated upstream by the dispatcher.
        sensitivity = getattr(ctx, "extras", {}).get("confirm_sensitivity", tool.sensitivity)
        summary = getattr(ctx, "extras", {}).get("confirm_summary")
        detail = f"  {summary}\n" if summary else ""
        prompt = (
            f"\n[confirmación requerida] herramienta {tool.name!r} "
            f"({sensitivity}) con args:\n  {args.model_dump_json()}\n{detail}"
            "  ¿autorizar? [y/N]: "
        )
        # Print to stderr so stdout stays clean for the assistant text.
        print(prompt, end="", file=out_stream, flush=True)
        line = await asyncio.to_thread(in_stream.readline)
        return line.strip().lower() in {"y", "yes", "s", "si", "sí"}

    return _confirm


# ── Wiring ─────────────────────────────────────────────────────────────


def _build_env() -> dict[str, str]:
    """Merge `.env` then process env (process env wins)."""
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
    return await build_memory(get_settings(), master_key)


def _build_knowledge_store(settings: Settings) -> KnowledgeStore:
    from jarvis_core.memory.crypto import MemoryCipher

    cipher = MemoryCipher(settings.master_key or "dev-only-insecure-key")
    embedder = make_embedder(settings.embed_model)
    return KnowledgeStore(
        path=settings.resolved_lancedb_path(),
        embedder=embedder,
        cipher=cipher,
    )


def _build_dispatcher(confirm_provider: ConfirmationProvider | None) -> ToolDispatcher:
    settings = get_settings()
    allowed = {a.strip().lower() for a in settings.allowed_apps.split(",") if a.strip()}
    knowledge_store = _build_knowledge_store(settings)

    d = ToolDispatcher(confirmation_provider=confirm_provider)
    d.register(GetTimeTool())
    d.register(RecallTool())
    d.register(ShellRunTool(workspace=settings.workspace))
    d.register(FileReadTool(workspace=settings.workspace))
    d.register(FileWriteTool(workspace=settings.workspace))
    d.register(AppLaunchTool(allowed=allowed, extra_map=settings.parsed_app_commands()))
    d.register(WebFetchTool())
    d.register(WebSearchTool())
    d.register(KnowledgeSearchTool(store=knowledge_store))
    d.register(CodeRunTool())
    d.register(BrowserOpenTool())
    d.register(BrowserSnapshotTool())
    d.register(BrowserSelectTool())
    d.register(BrowserScreenshotTool())
    d.register(BrowserClickTool())
    d.register(BrowserExtractTool())
    d.register(BrowserFillTool())
    d.register(BrowserCloseTool())
    d.register(CodingAgentTool())
    d.register(CodingAgentStatusTool())
    d.register(ListCodingBackendsTool())
    # Desktop observation (accessibility tree as text), off unless enabled in .env.
    desktop = desktop_server(settings)
    if desktop is not None:
        d.register(DesktopObserveTool(desktop, env_file=ENV_FILE))
        if settings.desktop_actions_enabled:
            GUARD.max_steps = settings.desktop_max_steps
            for action in build_desktop_action_tools(
                desktop,
                autonomy=settings.desktop_autonomy,
                env_file=ENV_FILE,
                log_path=settings.data_dir / "desktop_actions.jsonl",
            ):
                d.register(action)
    # Google integrations (Calendar/Gmail/Drive) — DEPRECATED 2026-08:
    # All personal-account actions now go through the supervised BrowserOS
    # browser (browser-first, D4). The API clients are kept in
    # `integrations/google/` for reference but are NOT registered here — the
    # model must use `browser_open`/`browser_click`/etc. to operate Gmail/
    # Calendar/Drive via the real UI. This removes the
    # "integración no configurada" error and forces browser execution.
    return d


# ── Command ────────────────────────────────────────────────────────────


@app.command()
def chat(
    text: Annotated[str, typer.Argument(help="Mensaje para Jarvis.")],
    session: Annotated[
        str | None,
        typer.Option(
            "--session",
            "-s",
            help="ID de sesión a continuar. Si no se da, se crea una nueva.",
        ),
    ] = None,
    use_bridge: Annotated[
        bool,
        typer.Option(
            "--bridge/--no-bridge",
            help="Usar dispatch conversational-bridge (respuesta inmediata + heavy en background).",
        ),
    ] = False,
    consent: Annotated[
        bool,
        typer.Option(
            "--consent",
            help="Otorgar consentimiento previo para rutas que lo requieran.",
        ),
    ] = False,
    timezone: Annotated[
        str | None,
        typer.Option(
            "--timezone",
            "-z",
            help="IANA timezone para inyectar hora local en el prompt (ej. America/Santiago).",
        ),
    ] = None,
    config_providers: Annotated[
        str | None,
        typer.Option("--config-providers", help="Ruta a providers.yaml."),
    ] = None,
    config_router: Annotated[
        str | None,
        typer.Option("--config-router", help="Ruta a router.yaml."),
    ] = None,
) -> None:
    """Envía un mensaje a Jarvis y muestra la respuesta."""
    code = asyncio.run(
        _run(
            text=text,
            session_id=session,
            use_bridge=use_bridge,
            consent_granted=consent,
            timezone=timezone,
            config_providers=config_providers,
            config_router=config_router,
        )
    )
    raise typer.Exit(code)


async def _run(
    *,
    text: str,
    session_id: str | None,
    use_bridge: bool,
    consent_granted: bool,
    timezone: str | None,
    config_providers: str | None,
    config_router: str | None,
) -> int:
    settings = get_settings()
    # Honour a remembered one-time cloud-routing consent (granted via the TUI or
    # the setting) so `jarvis "…"` stays autonomous without re-passing --consent.
    if not consent_granted:
        from jarvis_core.consent import is_personal_cloud_consented

        consent_granted = settings.consent_personal_cloud or is_personal_cloud_consented(
            settings.consent_state_path
        )
    if not settings.master_key:
        print(
            "[error] JARVIS_MASTER_KEY no está definido — no puedo abrir la memoria cifrada.\n"
            "         Genera una clave (p.ej. `python -c 'import secrets; "
            "print(secrets.token_urlsafe(48))'`) y agrégala a .env.",
            file=sys.stderr,
        )
        return 2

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

    classifier = make_classifier(matrix, registry)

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
    # First "yes" per `confirm` tool holds for this CLI run (session consent).
    dispatcher = _build_dispatcher(SessionConsentCache().wrap(make_cli_confirm()))
    orch = Orchestrator(
        memory=memory,
        router=router,
        dispatcher=dispatcher,
        timezone=timezone,
        owner_email=settings.owner_email,
        routing_shadow=make_routing_shadow(settings),
        jev_router=make_jev_router(settings),
    )

    try:
        try:
            out = await orch.process_text(
                text,
                session_id=session_id,
                use_bridge=use_bridge,
                consent_granted=consent_granted,
            )
        except ConsentRequiredError as e:
            primary = e.decision.primary
            print(
                f"\n[consentimiento requerido] la ruta primaria es "
                f"{primary.provider_name} ({e.decision.classification.sensitivity}). "
                "Vuelve a invocar con --consent si autorizas.",
                file=sys.stderr,
            )
            return 3
        except RouterError as e:
            print(f"\n[error] el router agotó la cadena: {e}", file=sys.stderr)
            return 4

        # Stdout = assistant text, only. Stderr = metadata.
        print(out.immediate)
        print(
            f"\n[meta] session={out.session_id} provider={out.response.provider} "
            f"model={out.response.model}",
            file=sys.stderr,
        )

        if out.heavy_handle is not None:
            print("[bridge] esperando respuesta del modelo pesado…", file=sys.stderr)
            try:
                heavy = await out.heavy_handle.result()
            except Exception as e:
                print(f"[bridge] heavy falló: {e}", file=sys.stderr)
            else:
                print("\n--- respuesta extendida ---")
                from jarvis_core.mood import extract_mood

                print(extract_mood(heavy.content)[0])
                await orch.persist_heavy_response(out.session_id, heavy)

        return 0
    finally:
        await registry.aclose()
        await close_memory


@app.command()
def ingest(
    path: Annotated[Path, typer.Argument(help="File or directory to ingest.")],
    chunk_size: Annotated[int, typer.Option("--chunk-size", "-c", help="Chars per chunk.")] = 0,
    overlap: Annotated[int, typer.Option("--overlap", "-o", help="Overlap chars.")] = 0,
) -> None:
    """Index a file or directory tree into the knowledge store."""

    async def _run() -> int:
        settings = get_settings()
        cs = chunk_size or settings.chunk_size
        ov = overlap or settings.chunk_overlap
        store = _build_knowledge_store(settings)

        from jarvis_core.ingest.pipeline import IngestPipeline

        pipeline = IngestPipeline(store=store, chunk_size=cs, overlap=ov)
        print(f"Indexando {path} …", file=sys.stderr)
        result = await pipeline.run(path)
        print(
            f"✓ {result.files_processed} archivo(s), {result.chunks_stored} chunks.",
            file=sys.stderr,
        )
        if result.files_skipped:
            print(f"  Saltados (sin texto): {result.files_skipped}", file=sys.stderr)
        for err in result.errors:
            print(f"  [error] {err}", file=sys.stderr)
        return 0 if not result.errors else 1

    raise SystemExit(asyncio.run(_run()))


@app.command()
def pair() -> None:
    """Genera un código de emparejamiento para un nuevo dispositivo (Phase 4.1).

    El código es de un solo uso y expira (JARVIS_PAIRING_TTL, 5 min por defecto).
    El dispositivo lo canjea en `POST /v1/pair` del Hub y recibe su token.
    """
    import time as _time

    from jarvis_core.gateway.devices import PairingCodes, format_code

    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    codes = PairingCodes(
        settings.data_dir / "pairing_code.json",
        ttl_seconds=settings.pairing_ttl_seconds,
    )
    code, expires_at = codes.issue()
    minutes = max(1, round((expires_at - _time.time()) / 60))
    print(f"Código de emparejamiento: {format_code(code)}", file=sys.stderr)
    print(f"Expira en ~{minutes} min (un solo uso).", file=sys.stderr)
    print(
        "\nEn el dispositivo nuevo:\n"
        f"  curl -X POST http://<hub>:{settings.port}/v1/pair \\\n"
        '       -H "Content-Type: application/json" \\\n'
        f'       -d \'{{"code": "{code}", "name": "<nombre-del-dispositivo>"}}\'\n'
        "\nGuarda el token de la respuesta — no se vuelve a mostrar.",
        file=sys.stderr,
    )


@app.command(name="app")
def open_app(
    no_browser: Annotated[
        bool, typer.Option("--no-browser", help="Solo imprime el enlace, no abre el navegador.")
    ] = False,
    install: Annotated[
        bool,
        typer.Option(
            "--install",
            help="Crea ~/Applications/Jarvis.app: un ícono que abre la app con doble clic.",
        ),
    ] = False,
) -> None:
    """Abre la app web de Jarvis en este Mac, ya emparejada (un solo uso, 5 min).

    Emite un código de emparejamiento y abre http://127.0.0.1:<port>/app/?pair=CODE.
    Va en la query y no en el fragmento (#) porque macOS puede perder el fragmento
    al pasarle la URL a Safari. El código es de un solo uso y la página lo canjea
    y lo borra de la barra al instante; quien lea el log local ya puede emitir
    códigos. Solo para el navegador del propio Hub.
    """
    import webbrowser

    from jarvis_core.gateway.devices import PairingCodes

    if install:
        bundle = _install_app_bundle(Path.home() / "Applications")
        print(
            f"Listo: {bundle}\n"
            "Ábrelo con doble clic o desde Spotlight (Jarvis); puedes arrastrarlo al Dock.",
            file=sys.stderr,
        )
        return
    settings = get_settings()
    pwa_dir = REPO_ROOT / "apps" / "mobile-pwa" / "out"
    if not pwa_dir.is_dir():
        print(
            "La app web no está compilada. Ejecuta:\n"
            "  cd apps/mobile-pwa && npm ci && npm run build\n"
            "y reinicia el servicio.",
            file=sys.stderr,
        )
        raise typer.Exit(1)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    codes = PairingCodes(
        settings.data_dir / "pairing_code.json",
        ttl_seconds=settings.pairing_ttl_seconds,
    )
    code, _ = codes.issue()
    url = f"http://127.0.0.1:{settings.port}/app/?pair={code}"
    if no_browser or not webbrowser.open(url):
        print(f"Abre en el navegador de este equipo:\n  {url}", file=sys.stderr)
    else:
        print("Abriendo Jarvis en el navegador…", file=sys.stderr)


_APP_INFO_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" \
"http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Jarvis</string>
  <key>CFBundleIdentifier</key><string>local.jarvis.app-launcher</string>
  <key>CFBundleExecutable</key><string>Jarvis</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>1</string>
</dict>
</plist>
"""


def _install_app_bundle(apps_dir: Path) -> Path:
    """Write a minimal macOS .app that runs `jarvis app` from this checkout."""
    import shlex

    jarvis_bin = Path(sys.argv[0]).resolve()
    if jarvis_bin.name != "jarvis":
        jarvis_bin = REPO_ROOT / "apps" / "core" / ".venv" / "bin" / "jarvis"
    contents = apps_dir / "Jarvis.app" / "Contents"
    macos = contents / "MacOS"
    macos.mkdir(parents=True, exist_ok=True)
    (contents / "Info.plist").write_text(_APP_INFO_PLIST, encoding="utf-8")
    launcher = macos / "Jarvis"
    launcher.write_text(f"#!/bin/sh\nexec {shlex.quote(str(jarvis_bin))} app\n", encoding="utf-8")
    launcher.chmod(0o755)
    return apps_dir / "Jarvis.app"


devices_app = typer.Typer(add_completion=False, no_args_is_help=True)
app.add_typer(devices_app, name="devices", help="Gestiona los dispositivos emparejados.")


def _device_store() -> Any:
    from jarvis_core.gateway.devices import DeviceStore

    settings = get_settings()
    return DeviceStore(settings.data_dir / "devices.json")


@devices_app.command(name="list")
def devices_list() -> None:
    """Lista los dispositivos emparejados con el Hub."""
    devices = _device_store().list_devices()
    if not devices:
        print("No hay dispositivos emparejados.", file=sys.stderr)
        return
    for d in devices:
        caps = ",".join(d.capabilities) or "-"
        last = d.last_seen or "nunca"
        print(f"{d.device_id}  {d.name:<24} caps={caps:<20} visto={last}")


@devices_app.command(name="revoke")
def devices_revoke(
    device_id: Annotated[str, typer.Argument(help="ID del dispositivo (ver `devices list`).")],
) -> None:
    """Revoca un dispositivo — su token deja de valer inmediatamente."""
    if _device_store().revoke(device_id):
        print(f"✓ Dispositivo {device_id} revocado.", file=sys.stderr)
    else:
        print(f"✗ No existe el dispositivo {device_id}.", file=sys.stderr)
        raise typer.Exit(1)


@app.command(name="google-auth")
def google_auth() -> None:
    """Autorizar Google (Calendar/Gmail/Drive) — flujo OAuth de una sola vez.

    Requiere un OAuth client 'desktop' en secrets/google_credentials.json.
    Guía de setup: docs/setup/google-integration.md.
    """
    from jarvis_core.integrations.google.auth import GoogleAuthError, run_oauth_flow

    settings = get_settings()
    try:
        print("Abriendo el navegador para autorizar el acceso a Google…", file=sys.stderr)
        run_oauth_flow(settings.google_credentials_path, settings.google_token_path)
    except GoogleAuthError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        raise typer.Exit(1) from exc
    print(f"✓ Token guardado en {settings.google_token_path}", file=sys.stderr)


@app.command()
def setup() -> None:
    """Elige los servicios que Jarvis usará e inicia sesión en ellos (guiado)."""
    from jarvis_core.connections.cli import run, run_setup
    from jarvis_core.connections.store import ConnectionStore

    store = ConnectionStore(get_settings().data_dir / "connections.json")
    run(lambda: run_setup(store))


@app.command()
def conexiones(
    login: Annotated[
        bool, typer.Option("--login", help="Reabrir sin preguntar las sesiones vencidas.")
    ] = False,
    quitar: Annotated[
        str | None, typer.Option("--quitar", help="Quita una conexión por su nombre o id.")
    ] = None,
    listar: Annotated[
        bool, typer.Option("--listar", help="Solo lista, sin comprobar sesiones.")
    ] = False,
) -> None:
    """Estado de tus conexiones: comprueba qué sesiones siguen activas."""
    from jarvis_core.connections.cli import print_connections, run, run_status
    from jarvis_core.connections.store import ConnectionStore

    store = ConnectionStore(get_settings().data_dir / "connections.json")
    if quitar:
        match = next(
            (
                c
                for c in store.load()
                if quitar in {c.id, c.label} or quitar.lower() == c.label.lower()
            ),
            None,
        )
        if match is None or not store.remove(match.id):
            print(f"✗ No encontré la conexión {quitar!r}", file=sys.stderr)
            raise typer.Exit(1)
        print(f"✓ Quitada: {match.label}")
        return
    if listar:
        print_connections(store.load())
        return
    run(lambda: run_status(store, login=login))


def main() -> None:
    """Entry point for the `jarvis` script defined in pyproject.

    Allows `jarvis "texto"` as shorthand for `jarvis chat "texto"`.
    Any first argument that is not a known subcommand and not --help is
    treated as a chat message (or a chat option flag).
    """
    import sys

    # Derive subcommand names from the registered typer commands so the
    # shorthand never drifts when a new command is added (e.g. google-auth).
    _subcmds = {
        (ci.name or ci.callback.__name__.replace("_", "-"))
        for ci in app.registered_commands
        if ci.callback is not None
    }
    # Sub-typers (e.g. `jarvis devices …`) register as groups, not commands.
    _subcmds |= {gi.name for gi in app.registered_groups if gi.name}
    if len(sys.argv) > 1 and sys.argv[1] not in _subcmds and sys.argv[1] not in {"--help", "-h"}:
        sys.argv.insert(1, "chat")
    app()


if __name__ == "__main__":
    main()
