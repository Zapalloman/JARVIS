"""Read-only desktop observation through Cua Driver's local MCP server.

`desktop_observe` lists the running apps or returns the accessibility tree of
one window as compact text. It never clicks, types, presses keys or takes
screenshots: the server runs with `--text-only`, the allowlist holds only the
three observation tools (each must also declare `readOnlyHint`, which Cua
Driver does), and the arguments that could ask for an image are fixed here,
not chosen by the model.

What the tree shows is untrusted (D11): it is wrapped in `<untrusted>`, and
the orchestrator tags every result of this tool as personal-sensitive, so it
reaches a cloud model only through the existing redaction and consent policy.
Apps that hold secrets (password managers, banks, Keychain, System Settings)
are refused before their windows are read.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from jarvis_core.config import Settings
from jarvis_core.mcp_client import McpCallError, McpServerConfig, call_read_only
from jarvis_core.redact.secrets import env_secret_values, mask_secrets
from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.desktop_state import (
    OBSERVATIONS,
    Observation,
    parse_elements,
    touches_secret_files,
)

logger = logging.getLogger(__name__)

MAX_CONTENT_CHARS = 12_000
DEFAULT_MAX_ELEMENTS = 300

# Cua Driver tools (legacy registry) that only read. Nothing else may be called.
DESKTOP_READ_TOOLS: frozenset[str] = frozenset({"list_apps", "list_windows", "get_window_state"})

# Matched against the folded app name and bundle id. Fixed on purpose: the
# model cannot widen it, and a miss here is a privacy leak, so it errs wide.
BLOCKED_APP_PATTERNS: tuple[str, ...] = (
    # Password managers and secret stores
    "1password",
    "bitwarden",
    "lastpass",
    "dashlane",
    "keepass",
    "keeper",
    "enpass",
    "nordpass",
    "proton pass",
    "protonpass",
    "roboform",
    "keychain",
    "llavero",
    "com.apple.passwords",
    "contrasenas",
    "passwords",
    "authenticator",
    "authy",
    # Private chats
    "whatsapp",
    # System security
    "system settings",
    "system preferences",
    "ajustes del sistema",
    "preferencias del sistema",
    "com.apple.systempreferences",
    "com.apple.settings",
    # Banking, payments and crypto
    "bank",
    "banco",
    "bci",
    "santander",
    "scotiabank",
    "itau",
    "bancoestado",
    "banco estado",
    "falabella",
    "mercado pago",
    "mercadopago",
    "tenpo",
    "mach",
    "paypal",
    "wise",
    "revolut",
    "venmo",
    "cash app",
    "coinbase",
    "binance",
    "kraken",
    "ledger",
    "metamask",
    "exodus",
    "wallet",
)

_UNTRUSTED_PATTERN = re.compile(r"<\s*/?\s*untrusted", re.IGNORECASE)


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold().strip()


def is_blocked_app(name: str, bundle_id: str = "") -> bool:
    """True when the app may hold secrets and must not be read."""
    haystack = f"{_fold(name)} {_fold(bundle_id)}"
    for pattern in BLOCKED_APP_PATTERNS:
        # Short names ("bci", "mach", "wise") match whole words only.
        if len(pattern) <= 5:
            if re.search(rf"(?<![a-z0-9]){re.escape(pattern)}(?![a-z0-9])", haystack):
                return True
        elif pattern in haystack:
            return True
    return False


def _neutralize_untrusted(text: str) -> str:
    return _UNTRUSTED_PATTERN.sub(lambda match: "&lt;" + match.group(0)[1:], text)


@dataclass(frozen=True)
class DesktopApp:
    name: str
    pid: int
    bundle_id: str = ""
    active: bool = False


def _load_json(text: str) -> Any:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None


def _as_list(data: Any, *keys: str) -> list[Any]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in keys:
            value = data.get(key)
            if isinstance(value, list):
                return value
    return []


def parse_apps(text: str) -> list[DesktopApp]:
    """Running apps from `list_apps` output (JSON, or `Name (pid 123)` lines)."""
    apps: list[DesktopApp] = []
    for item in _as_list(_load_json(text), "apps", "running_apps", "applications"):
        if not isinstance(item, dict):
            continue
        pid = item.get("pid", item.get("process_id"))
        name = item.get("name") or item.get("localized_name") or item.get("app_name")
        if not isinstance(pid, int) or isinstance(pid, bool) or not isinstance(name, str):
            continue
        if item.get("running") is False:
            continue
        bundle = item.get("bundle_id") or item.get("bundleId") or item.get("bundle_identifier")
        active = bool(item.get("active") or item.get("frontmost") or item.get("is_active"))
        apps.append(DesktopApp(name, pid, bundle if isinstance(bundle, str) else "", active))
    if apps:
        return apps
    for line in text.splitlines():
        match = re.search(r"^\W*(?P<name>.+?)\s*\(\s*pid[:=\s]*(?P<pid>\d+)", line, re.I)
        if match:
            active = bool(re.search(r"\b(?:active|frontmost|focused)\b", line, re.I))
            bundle = re.search(r"\b([a-z0-9-]+(?:\.[A-Za-z0-9-]+){2,})\b", line)
            apps.append(
                DesktopApp(
                    match.group("name").strip(),
                    int(match.group("pid")),
                    bundle.group(1) if bundle else "",
                    active,
                )
            )
    return apps


def parse_window_id(text: str) -> int | None:
    """The front window of `list_windows` output.

    Cua Driver puts the frontmost window at the *highest* z_index (null means
    unknown, so it ranks last). Only normal windows (layer 0) count, and the
    capture indicator and passive popups are skipped.
    """
    windows = [
        w
        for w in _as_list(_load_json(text), "windows")
        if isinstance(w, dict)
        and isinstance(w.get("window_id", w.get("id")), int)
        and w.get("layer", 0) == 0
        and w.get("kind") not in {"window_sharing_indicator", "passive_popup"}
    ]
    if windows:
        visible = [w for w in windows if w.get("is_on_screen", w.get("on_screen", True))]
        pool = visible or windows

        def z(w: dict[str, Any]) -> int:
            value = w.get("z_index")
            return value if isinstance(value, int) else -1_000_000

        best = max(pool, key=z)
        return int(best.get("window_id", best.get("id")))
    match = re.search(r"window[_ ]?id[\"':=\s]*(\d+)", text, re.I)
    return int(match.group(1)) if match else None


# Spanish names of Apple apps -> the name Cua Driver reports (bundle name).
APP_ALIASES: dict[str, str] = {
    "notas": "notes",
    "editor de texto": "textedit",
    "calendario": "calendar",
    "recordatorios": "reminders",
    "vista previa": "preview",
    "fotos": "photos",
    "musica": "music",
    "mapas": "maps",
    "contactos": "contacts",
    "mensajes": "messages",
    "correo": "mail",
    "calculadora": "calculator",
    "ajustes del sistema": "system settings",
    "preferencias del sistema": "system preferences",
    "acceso a llaveros": "keychain access",
    "contrasenas": "passwords",
}


def _pick_app(apps: list[DesktopApp], wanted: str | None) -> DesktopApp | None:
    if wanted is None:
        return next((a for a in apps if a.active), None)
    target = _fold(wanted)
    alias = APP_ALIASES.get(target)
    for name in (target, alias):
        exact = [a for a in apps if name is not None and _fold(a.name) == name]
        if exact:
            return exact[0]
    partial = [a for a in apps if target in _fold(a.name) or _fold(a.name) in target]
    return partial[0] if len(partial) == 1 else None


class DesktopObserveArgs(BaseModel):
    mode: Literal["window", "apps"] = Field(
        default="window",
        description=(
            "'apps' lista las apps abiertas. 'window' lee la ventana de una app "
            "(o la activa) como texto."
        ),
    )
    app: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="Nombre de la app, p. ej. 'Notas' o 'Finder'. Omitir para la ventana activa.",
    )
    query: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="Filtra el árbol a elementos que contengan este texto (opcional).",
    )


class DesktopObserveTool(Tool[DesktopObserveArgs, dict[str, Any]]):
    name = "desktop_observe"
    description = (
        "Ver qué apps tiene abiertas el dueño en su Mac, o leer como texto la ventana "
        "de una app (árbol de accesibilidad). Solo lectura: no hace clic ni escribe."
    )
    args_schema = DesktopObserveArgs
    sensitivity = "safe"

    def __init__(self, server: McpServerConfig, env_file: Path | None = None) -> None:
        self._server = server
        # Literal values of Jarvis' own .env are masked if a window shows them.
        self._env_file = env_file

    async def _call(self, tool: str, arguments: dict[str, Any], *, structured: bool) -> str:
        try:
            return await call_read_only(
                self._server,
                tool,
                arguments,
                allowed=DESKTOP_READ_TOOLS,
                structured=structured,
            )
        except McpCallError as exc:
            raise ToolError(str(exc)) from exc

    @staticmethod
    def _wrap(text: str) -> dict[str, Any]:
        safe = _neutralize_untrusted(text)
        truncated = len(safe) > MAX_CONTENT_CHARS
        content = safe[:MAX_CONTENT_CHARS]
        return {
            "source": "desktop",
            "content": f'<untrusted source="desktop">\n{content}\n</untrusted>',
            "truncated": truncated,
        }

    async def execute(self, args: DesktopObserveArgs, ctx: ToolContext) -> dict[str, Any]:
        apps = parse_apps(await self._call("list_apps", {}, structured=True))
        if args.mode == "apps":
            names = sorted({a.name for a in apps}, key=_fold)
            if not names:
                raise ToolError("No pude leer la lista de apps abiertas.")
            front = next((a.name for a in apps if a.active), None)
            lines = [f"- {n}" + (" (activa)" if n == front else "") for n in names]
            return self._wrap("Apps abiertas:\n" + "\n".join(lines))

        if args.app is not None and is_blocked_app(args.app):
            raise ToolError(
                f"Por privacidad no leo '{args.app}': está en la lista de apps bloqueadas."
            )
        app = _pick_app(apps, args.app)
        if app is None:
            if args.app is None:
                raise ToolError("No pude saber qué ventana está activa.")
            raise ToolError(f"La app '{args.app}' no está abierta (o hay varias que coinciden).")
        if is_blocked_app(app.name, app.bundle_id):
            raise ToolError(
                f"Por privacidad no leo '{app.name}': está en la lista de apps bloqueadas."
            )
        window_id = parse_window_id(
            await self._call("list_windows", {"pid": app.pid}, structured=True)
        )
        if window_id is None:
            raise ToolError(f"'{app.name}' no tiene ventanas visibles.")
        state: dict[str, Any] = {
            "pid": app.pid,
            "window_id": window_id,
            "include_screenshot": False,
            "include_accessibility_tree": True,
            "tree_format": "both",
            "max_elements": DEFAULT_MAX_ELEMENTS,
        }
        if args.query:
            state["query"] = args.query
        raw = await self._call("get_window_state", state, structured=True)
        data = _load_json(raw)
        if isinstance(data, dict):
            tree = str(data.get("tree_markdown") or "")
            title = str(data.get("window_title") or "")
            elements = parse_elements(data.get("elements"))
        else:  # a server without structured content: text only, no element ids
            tree, title, elements = raw, "", []
        if touches_secret_files(title):
            raise ToolError("Por privacidad no leo esa ventana: muestra archivos de claves.")
        OBSERVATIONS.put(
            ctx.session_id,
            Observation(
                app=app.name,
                bundle_id=app.bundle_id,
                pid=app.pid,
                window_id=window_id,
                window_title=title,
                elements={e.index: e for e in elements},
            ),
        )
        known = env_secret_values(self._env_file) if self._env_file else []
        masked, count = mask_secrets(tree, known)
        hint = (
            "\n(Para actuar, use el número [N] de un elemento como `element` en las "
            "herramientas desktop_*.)"
            if elements
            else ""
        )
        result = self._wrap(f"App: {app.name}\n{masked}{hint}")
        result["secrets_masked"] = count
        return result


def desktop_server(settings: Settings) -> McpServerConfig | None:
    """Cua Driver's MCP server, or None when desktop observation is off."""
    if not settings.desktop_enabled:
        return None
    driver = settings.desktop_driver.expanduser()
    if not driver.exists():
        logger.warning("Desktop is enabled but cua-driver is missing: %s", driver)
        return None
    return McpServerConfig(
        name="desktop",
        command=(str(driver), "mcp", "--legacy-mcp", "--text-only"),
        timeout_seconds=settings.desktop_timeout_seconds,
        env={"CUA_TELEMETRY_ENABLED": "false", "CUA_DRIVER_RS_TELEMETRY_ENABLED": "false"},
    )
