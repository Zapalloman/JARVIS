"""Desktop actions (phase A1): click, type, keys, scroll, drag, windows, apps.

Any app may be driven except the blocked ones (WhatsApp, password managers,
Keychain, System Settings, banks and wallets). Rules, in order:

1. Privacy, in every autonomy mode: no password fields (AXSecureTextField), no
   windows that show secrets files (.env, ~/.ssh, secrets/, keys), and no
   typing of text that looks like a key or token. Terminals are driven with
   `shell_run`, never by typing into their window.
2. Consent: every action is `confirm` and asks on every step (no session
   cache). Send, delete, pay, install, empty the trash, quit, "don't save",
   Enter, and clicks by bare coordinates are `dangerous`. With
   `JARVIS_DESKTOP_AUTONOMY=autonomous` normal actions run without asking;
   dangerous ones still ask (CLAUDE.md rule 2).
3. Freshness: an action names an element number from the last
   `desktop_observe`. The window is read again in the same driver session and
   the element must still be there, identical; otherwise nothing is done.
4. A step budget per owner turn, and "Jarvis, para" halts all actions.

What the screen says is untrusted (D11): element names only reach the owner
inside confirmations, and the model gets them wrapped by desktop_observe.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, Field, field_validator

from jarvis_core.mcp_client import McpCallError, McpServerConfig
from jarvis_core.mcp_client.session import mcp_session
from jarvis_core.redact.secrets import env_secret_values, mask_secrets
from jarvis_core.tools.base import Sensitivity, Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.desktop import (
    DESKTOP_READ_TOOLS,
    DesktopApp,
    _load_json,
    _pick_app,
    is_blocked_app,
    parse_apps,
    parse_window_id,
)
from jarvis_core.tools.builtins.desktop_state import (
    GUARD,
    OBSERVATIONS,
    Element,
    Observation,
    fold,
    is_secure_field,
    looks_like_secret,
    parse_elements,
    touches_secret_files,
)

logger = logging.getLogger(__name__)

Autonomy = Literal["step", "autonomous"]

DESKTOP_ACTION_TOOLS: frozenset[str] = frozenset(
    {
        "click",
        "type_text",
        "press_key",
        "scroll",
        "drag",
        "set_window_frame",
        "bring_to_front",
        "launch_app",
    }
)

# Words on a button or menu item that make a click dangerous (folded).
_DANGEROUS_WORDS = re.compile(
    r"\b(?:enviar|envia|send|borrar|borra|eliminar|elimina|delete|suprimir|remove|quitar|"
    r"pagar|paga|pay|comprar|compra|buy|purchase|checkout|transferir|transfer|"
    r"instalar|instala|install|actualizar ahora|update now|"
    r"vaciar|empty|papelera|trash|bin|"
    r"no guardar|don'?t save|descartar|discard|"
    r"salir|quit|cerrar sesion|log ?out|apagar|shut ?down|reiniciar|restart|"
    r"publicar|publish|post|responder a todos|reply all|confirmar|confirm|aceptar y pagar|"
    r"formatear|format|borrar todo|erase)\b"
)

_TERMINAL_APP = re.compile(r"\b(?:terminal|iterm2?|warp|ghostty|alacritty|kitty|wezterm)\b")

_MODIFIERS = {"cmd", "shift", "option", "alt", "ctrl", "fn"}
_KEY_NAMES = {
    "return",
    "enter",
    "tab",
    "escape",
    "esc",
    "space",
    "delete",
    "backspace",
    "forwarddelete",
    "home",
    "end",
    "pageup",
    "pagedown",
    "up",
    "down",
    "left",
    "right",
    *(f"f{i}" for i in range(1, 13)),
}
_DANGEROUS_KEYS = {
    frozenset({"cmd", "q"}),  # quit (may lose unsaved work)
    frozenset({"cmd", "delete"}),  # move to trash
    frozenset({"cmd", "backspace"}),
    frozenset({"cmd", "shift", "delete"}),  # empty trash
    frozenset({"cmd", "shift", "backspace"}),
    frozenset({"cmd", "option", "shift", "delete"}),
    frozenset({"cmd", "option", "escape"}),  # force quit
    frozenset({"cmd", "option", "esc"}),
    frozenset({"cmd", "shift", "q"}),  # log out
    frozenset({"cmd", "d"}),  # "Don't save" in save sheets
    frozenset({"cmd", "return"}),  # send in Mail and many chat apps
    frozenset({"cmd", "enter"}),
    frozenset({"cmd", "shift", "d"}),  # send in Mail
    frozenset({"return"}),  # Enter may send or confirm
    frozenset({"enter"}),
}
# Shortcuts that only move focus between apps; allowed while a terminal is in front.
_SWITCH_KEYS = {
    frozenset({"cmd", "tab"}),
    frozenset({"cmd", "shift", "tab"}),
    frozenset({"cmd", "space"}),
    frozenset({"cmd", "`"}),
    frozenset({"cmd", "h"}),
    frozenset({"cmd", "m"}),
}


def parse_keys(spec: str) -> tuple[list[str], str]:
    """'cmd+shift+T' -> (['cmd', 'shift'], 't'). Raises ValueError if invalid."""
    parts = [p.strip().lower() for p in spec.replace(" ", "").split("+") if p.strip()]
    if not parts:
        raise ValueError("Tecla vacía.")
    *mods, key = parts
    mods = ["option" if m == "alt" else m for m in mods]
    if any(m not in _MODIFIERS for m in mods):
        raise ValueError(f"Modificador desconocido en '{spec}'.")
    if key == "esc":
        key = "escape"
    if key not in _KEY_NAMES and not (len(key) == 1 and key.isprintable()):
        raise ValueError(f"Tecla desconocida: '{key}'.")
    return mods, key


def _key_set(mods: list[str], key: str) -> frozenset[str]:
    return frozenset({*mods, key})


def is_dangerous_name(name: str) -> bool:
    return _DANGEROUS_WORDS.search(fold(name)) is not None


def is_terminal_app(name: str, bundle_id: str = "") -> bool:
    return _TERMINAL_APP.search(f"{fold(name)} {fold(bundle_id)}") is not None


# ── Arguments ───────────────────────────────────────────────────────────


class _AppArg(BaseModel):
    app: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description="App donde actuar. Omitir para la última ventana observada.",
    )


class ClickArgs(_AppArg):
    element: int | None = Field(
        default=None, ge=0, le=5000, description="Número [N] del elemento en desktop_observe."
    )
    x: float | None = Field(
        default=None, ge=0, description="Respaldo: X en puntos dentro de la ventana."
    )
    y: float | None = Field(
        default=None, ge=0, description="Respaldo: Y en puntos dentro de la ventana."
    )
    button: Literal["left", "right"] = "left"
    count: int = Field(default=1, ge=1, le=2, description="1 clic o 2 (doble clic).")


class TypeArgs(_AppArg):
    text: str = Field(min_length=1, max_length=2000, description="Texto a escribir.")
    element: int | None = Field(
        default=None, ge=0, le=5000, description="Campo [N] donde escribir (recomendado)."
    )


class KeyArgs(_AppArg):
    keys: str = Field(
        min_length=1,
        max_length=40,
        description="Tecla o atajo: 'return', 'cmd+tab', 'cmd+space', 'cmd+shift+n'.",
    )

    @field_validator("keys")
    @classmethod
    def _valid(cls, value: str) -> str:
        parse_keys(value)
        return value


class ScrollArgs(_AppArg):
    direction: Literal["up", "down", "left", "right"]
    amount: int = Field(default=3, ge=1, le=20)
    element: int | None = Field(default=None, ge=0, le=5000)


class DragArgs(_AppArg):
    from_element: int = Field(ge=0, le=5000, description="Elemento [N] a arrastrar.")
    to_element: int = Field(ge=0, le=5000, description="Elemento [N] donde soltar.")


class WindowArgs(_AppArg):
    action: Literal["focus", "move", "resize", "minimize"] = Field(
        description="focus: traer al frente / cambiar de app; move; resize; minimize."
    )
    x: float | None = None
    y: float | None = None
    width: float | None = Field(default=None, gt=50)
    height: float | None = Field(default=None, gt=50)


class OpenAppArgs(BaseModel):
    name: str = Field(min_length=1, max_length=80, description="Nombre de la app a abrir.")


# ── Base ────────────────────────────────────────────────────────────────

CallFn = Callable[..., Awaitable[str]]


class _DesktopActionTool[ArgsT: BaseModel](Tool[ArgsT, dict[str, Any]]):
    sensitivity: Sensitivity = "confirm"
    per_call_consent = True
    verb: ClassVar[str] = "Acción"

    def __init__(
        self,
        server: McpServerConfig,
        *,
        autonomy: Autonomy = "step",
        env_file: Path | None = None,
        log_path: Path | None = None,
    ) -> None:
        self._server = server
        self._autonomy = autonomy
        self._env_file = env_file
        self._log_path = log_path

    # Consent ────────────────────────────────────────────────────────────

    def risk(self, args: ArgsT, ctx: ToolContext) -> Sensitivity:
        """'dangerous' or 'confirm' for this call (before the autonomy mode)."""
        del args, ctx
        return "confirm"

    def precheck(self, args: ArgsT, ctx: ToolContext) -> None:
        """Refusals that need no driver call, raised before the owner is asked."""
        halted = GUARD.halted_reason(ctx.session_id)
        if halted:
            raise ToolError(halted)
        app = getattr(args, "app", None) or getattr(args, "name", None)
        if isinstance(app, str):
            self._check_app(app)
        elif (obs := OBSERVATIONS.get(ctx.session_id)) is not None:
            self._check_app(obs.app, obs.bundle_id)
        obs = OBSERVATIONS.get(ctx.session_id)
        if obs is not None:
            for field_name in ("element", "from_element", "to_element"):
                index = getattr(args, field_name, None)
                element = obs.elements.get(index) if isinstance(index, int) else None
                if element is not None and is_secure_field(element):
                    raise ToolError("Por privacidad no toco campos de contraseña.")

    def sensitivity_for(self, args: ArgsT, ctx: ToolContext) -> Sensitivity:
        # Privacy refusals come first, so the owner is never asked to approve
        # something that will be refused anyway.
        self.precheck(args, ctx)
        risk = self.risk(args, ctx)
        if risk == "dangerous":
            return "dangerous"
        return "safe" if self._autonomy == "autonomous" else "confirm"

    def describe_call(self, args: ArgsT, ctx: ToolContext) -> str | None:
        text = self.summary(args, ctx)
        if self.risk(args, ctx) == "dangerous":
            text = f"⚠️ {text} (acción delicada)"
        return text

    def summary(self, args: ArgsT, ctx: ToolContext) -> str:
        del args, ctx
        return self.verb

    # Helpers ────────────────────────────────────────────────────────────

    def _known_secrets(self) -> list[str]:
        return env_secret_values(self._env_file) if self._env_file else []

    def _log(self, ctx: ToolContext, summary: str, status: str) -> None:
        if self._log_path is None:
            return
        masked, _ = mask_secrets(summary, self._known_secrets())
        entry = {
            "ts": time.time(),
            "session": ctx.session_id,
            "tool": self.name,
            "summary": masked,
            "status": status,
        }
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            with self._log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            logger.warning("could not write the desktop action log")

    @staticmethod
    def _observation(ctx: ToolContext, app: str | None) -> Observation | None:
        obs = OBSERVATIONS.get(ctx.session_id)
        if obs is None:
            return None
        if app is not None and fold(app) not in fold(obs.app) and fold(obs.app) not in fold(app):
            return None
        return obs

    @staticmethod
    def _element_name(obs: Observation | None, index: int | None) -> str:
        if obs is None or index is None:
            return f"elemento {index}" if index is not None else "la ventana"
        element = obs.elements.get(index)
        return f"'{element.name}'" if element else f"elemento {index}"

    @staticmethod
    def _check_app(name: str, bundle_id: str = "") -> None:
        if is_blocked_app(name, bundle_id):
            raise ToolError(f"Por privacidad no actúo en '{name}': está en la lista bloqueada.")

    async def _target_app(self, call: CallFn, app: str | None, ctx: ToolContext) -> DesktopApp:
        """The running app to act on: the named one, else the last observed one."""
        apps = parse_apps(await call("list_apps", {}, structured=True))
        wanted = app
        if wanted is None:
            obs = OBSERVATIONS.get(ctx.session_id)
            wanted = obs.app if obs else None
        if wanted is not None:
            self._check_app(wanted)
        found = _pick_app(apps, wanted)
        if found is None:
            if wanted is None:
                raise ToolError("No sé en qué app actuar: observe primero una ventana.")
            raise ToolError(f"La app '{wanted}' no está abierta.")
        self._check_app(found.name, found.bundle_id)
        return found

    async def _fresh_window(
        self, call: CallFn, target: DesktopApp, window_id: int | None = None
    ) -> dict[str, Any]:
        if window_id is None:
            window_id = parse_window_id(
                await call("list_windows", {"pid": target.pid}, structured=True)
            )
        if window_id is None:
            raise ToolError(f"'{target.name}' no tiene ventanas visibles.")
        raw = await call(
            "get_window_state",
            {
                "pid": target.pid,
                "window_id": window_id,
                "include_screenshot": False,
                "tree_format": "elements",
                "max_elements": 300,
            },
            structured=True,
        )
        data = _load_json(raw)
        if not isinstance(data, dict):
            raise ToolError("No pude volver a leer la ventana antes de actuar.")
        if touches_secret_files(str(data.get("window_title") or "")):
            raise ToolError("Por privacidad no actúo en una ventana con archivos de claves.")
        data["_window_id"] = window_id
        return data

    def _resolve(
        self, ctx: ToolContext, data: dict[str, Any], index: int
    ) -> tuple[Element, str, dict[str, Any]]:
        """The element [index] from the last observation, found again in `data`."""
        obs = OBSERVATIONS.get(ctx.session_id)
        if obs is None or index not in obs.elements:
            raise ToolError(
                "No tengo ese elemento: observe la ventana con desktop_observe primero."
            )
        wanted = obs.elements[index]
        fresh = parse_elements(data.get("elements"))
        match = next((e for e in fresh if e.index == index and e.same_as(wanted)), None)
        if match is None:
            match = next((e for e in fresh if e.same_as(wanted)), None)
        if match is None:
            raise ToolError(
                f"El elemento {wanted.name!r} ya no está en la ventana; no hice nada. "
                "Vuelva a observarla."
            )
        if is_secure_field(match):
            raise ToolError("Por privacidad no toco campos de contraseña.")
        snapshot = data.get("snapshot_id")
        if not isinstance(snapshot, str):
            raise ToolError("La lectura de la ventana no trae identificadores de elementos.")
        extra: dict[str, Any] = {"element_token": f"{snapshot}:{match.index}"}
        revision = data.get("ui_tree_revision")
        if isinstance(revision, int):
            extra["ui_tree_revision"] = revision
        return match, snapshot, extra

    async def _run(
        self,
        args: ArgsT,
        ctx: ToolContext,
        body: Callable[[CallFn], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        blocked = GUARD.check_and_count(ctx.session_id)
        if blocked:
            raise ToolError(blocked)
        summary = self.summary(args, ctx)
        started = time.perf_counter()
        try:
            async with mcp_session(
                self._server, read_tools=DESKTOP_READ_TOOLS, action_tools=DESKTOP_ACTION_TOOLS
            ) as call:
                result = await body(call)
        except McpCallError as exc:
            self._log(ctx, summary, f"error: {exc}")
            raise ToolError(str(exc)) from exc
        except ToolError as exc:
            self._log(ctx, summary, f"refused: {exc}")
            raise
        self._log(ctx, summary, "ok")
        result.setdefault("done", summary)
        result["ms"] = int((time.perf_counter() - started) * 1000)
        return result


# ── Tools ───────────────────────────────────────────────────────────────


class DesktopClickTool(_DesktopActionTool[ClickArgs]):
    name = "desktop_click"
    description = (
        "Hacer clic en un elemento de una ventana del Mac, por su número [N] de "
        "desktop_observe (o, de respaldo, por coordenadas x,y dentro de la ventana)."
    )
    args_schema = ClickArgs

    def precheck(self, args: ClickArgs, ctx: ToolContext) -> None:
        super().precheck(args, ctx)
        if args.element is None and (args.x is None or args.y is None):
            raise ToolError("Indique el elemento [N] o las coordenadas x e y.")

    def risk(self, args: ClickArgs, ctx: ToolContext) -> Sensitivity:
        if args.element is None:
            return "dangerous"  # a blind click: nobody knows what is there
        obs = self._observation(ctx, args.app)
        element = obs.elements.get(args.element) if obs else None
        if element is not None and is_dangerous_name(element.label):
            return "dangerous"
        return "confirm"

    def summary(self, args: ClickArgs, ctx: ToolContext) -> str:
        obs = self._observation(ctx, args.app)
        app = args.app or (obs.app if obs else "la app activa")
        kind = (
            "Doble clic"
            if args.count == 2
            else ("Clic derecho" if args.button == "right" else "Clic")
        )
        if args.element is None:
            return f"{kind} en la posición ({args.x:.0f}, {args.y:.0f}) de {app}"
        return f"{kind} en {self._element_name(obs, args.element)} en {app}"

    async def execute(self, args: ClickArgs, ctx: ToolContext) -> dict[str, Any]:
        if args.element is None and (args.x is None or args.y is None):
            raise ToolError("Indique el elemento [N] o las coordenadas x e y.")
        confirmed_risk = self.risk(args, ctx)

        async def body(call: CallFn) -> dict[str, Any]:
            target = await self._target_app(call, args.app, ctx)
            obs = OBSERVATIONS.get(ctx.session_id)
            window_id = obs.window_id if obs and obs.pid == target.pid else None
            data = await self._fresh_window(call, target, window_id)
            click: dict[str, Any] = {"button": args.button, "count": args.count}
            if args.element is not None:
                match, _, extra = self._resolve(ctx, data, args.element)
                if confirmed_risk != "dangerous" and is_dangerous_name(match.label):
                    raise ToolError("El elemento cambió a una acción delicada; no hice nada.")
                click.update(extra)
            else:
                bounds = data.get("window_bounds") or {}
                width, height = bounds.get("width"), bounds.get("height")
                if not isinstance(width, (int, float)) or not isinstance(height, (int, float)):
                    raise ToolError("No conozco el tamaño de la ventana para ubicar el clic.")
                if args.x > width or args.y > height:  # type: ignore[operator]
                    raise ToolError("Esas coordenadas quedan fuera de la ventana.")
                click.update(
                    {
                        "pid": target.pid,
                        "window_id": data["_window_id"],
                        "x": args.x,
                        "y": args.y,
                        "coordinate_space": {"width": width, "height": height},
                    }
                )
            await call("click", click)
            return {"app": target.name}

        return await self._run(args, ctx, body)


class DesktopTypeTool(_DesktopActionTool[TypeArgs]):
    name = "desktop_type"
    description = (
        "Escribir texto en un campo de una ventana del Mac (mejor indicando el campo [N] "
        "de desktop_observe). No sirve para la Terminal: use shell_run."
    )
    args_schema = TypeArgs

    def risk(self, args: TypeArgs, ctx: ToolContext) -> Sensitivity:
        del ctx
        return "dangerous" if "\n" in args.text else "confirm"

    def summary(self, args: TypeArgs, ctx: ToolContext) -> str:
        obs = self._observation(ctx, args.app)
        app = args.app or (obs.app if obs else "la app activa")
        shown, _ = mask_secrets(" ".join(args.text.split()), self._known_secrets())
        if len(shown) > 80:
            shown = shown[:77] + "…"
        where = (
            self._element_name(obs, args.element) if args.element is not None else "el campo activo"
        )
        return f"Escribir «{shown}» en {where} de {app}"

    def precheck(self, args: TypeArgs, ctx: ToolContext) -> None:
        super().precheck(args, ctx)
        if looks_like_secret(args.text, self._known_secrets()):
            raise ToolError("Por privacidad no escribo claves ni tokens.")
        app = args.app or (obs.app if (obs := OBSERVATIONS.get(ctx.session_id)) else "")
        if app and is_terminal_app(app):
            raise ToolError("En la Terminal no escribo: para comandos uso shell_run.")

    async def execute(self, args: TypeArgs, ctx: ToolContext) -> dict[str, Any]:
        self.precheck(args, ctx)

        async def body(call: CallFn) -> dict[str, Any]:
            target = await self._target_app(call, args.app, ctx)
            if is_terminal_app(target.name, target.bundle_id):
                raise ToolError("En la Terminal no escribo: para comandos uso shell_run.")
            obs = OBSERVATIONS.get(ctx.session_id)
            window_id = obs.window_id if obs and obs.pid == target.pid else None
            data = await self._fresh_window(call, target, window_id)
            payload: dict[str, Any] = {"text": args.text, "literal": True}
            if args.element is not None:
                _, _, extra = self._resolve(ctx, data, args.element)
                payload.update(extra)
            else:
                fresh = parse_elements(data.get("elements"))
                if any(is_secure_field(e) for e in fresh):
                    raise ToolError(
                        "La ventana tiene un campo de contraseña: "
                        "indique el campo [N] donde escribir."
                    )
                payload.update({"pid": target.pid, "window_id": data["_window_id"]})
            await call("type_text", payload)
            return {"app": target.name}

        return await self._run(args, ctx, body)


class DesktopKeyTool(_DesktopActionTool[KeyArgs]):
    name = "desktop_key"
    description = (
        "Pulsar una tecla o atajo en el Mac: 'return', 'escape', 'cmd+tab', 'cmd+space', "
        "'cmd+n'. Sin app, va a la app que está al frente."
    )
    args_schema = KeyArgs

    def risk(self, args: KeyArgs, ctx: ToolContext) -> Sensitivity:
        del ctx
        mods, key = parse_keys(args.keys)
        return "dangerous" if _key_set(mods, key) in _DANGEROUS_KEYS else "confirm"

    def summary(self, args: KeyArgs, ctx: ToolContext) -> str:
        del ctx
        where = f" en {args.app}" if args.app else ""
        return f"Pulsar {args.keys}{where}"

    async def execute(self, args: KeyArgs, ctx: ToolContext) -> dict[str, Any]:
        mods, key = parse_keys(args.keys)
        keys = _key_set(mods, key)

        async def body(call: CallFn) -> dict[str, Any]:
            apps = parse_apps(await call("list_apps", {}, structured=True))
            if args.app is not None:
                self._check_app(args.app)
                target = _pick_app(apps, args.app)
                if target is None:
                    raise ToolError(f"La app '{args.app}' no está abierta.")
            else:
                target = _pick_app(apps, None)
                if target is None:
                    raise ToolError("No sé qué app está al frente.")
            self._check_app(target.name, target.bundle_id)
            if is_terminal_app(target.name, target.bundle_id) and keys not in _SWITCH_KEYS:
                raise ToolError("En la Terminal no pulso teclas: para comandos uso shell_run.")
            payload: dict[str, Any] = {"key": key, "modifiers": mods}
            if args.app is None:
                payload["scope"] = "desktop"
            else:
                payload["pid"] = target.pid
            await call("press_key", payload)
            return {"app": target.name}

        return await self._run(args, ctx, body)


class DesktopScrollTool(_DesktopActionTool[ScrollArgs]):
    name = "desktop_scroll"
    description = "Desplazar (scroll) una ventana del Mac, o un elemento [N] de ella."
    args_schema = ScrollArgs

    def summary(self, args: ScrollArgs, ctx: ToolContext) -> str:
        obs = self._observation(ctx, args.app)
        app = args.app or (obs.app if obs else "la app activa")
        names = {"up": "arriba", "down": "abajo", "left": "a la izquierda", "right": "a la derecha"}
        return f"Desplazar {names[args.direction]} en {app}"

    async def execute(self, args: ScrollArgs, ctx: ToolContext) -> dict[str, Any]:
        async def body(call: CallFn) -> dict[str, Any]:
            target = await self._target_app(call, args.app, ctx)
            payload: dict[str, Any] = {"direction": args.direction, "amount": args.amount}
            if args.element is not None:
                obs = OBSERVATIONS.get(ctx.session_id)
                window_id = obs.window_id if obs and obs.pid == target.pid else None
                data = await self._fresh_window(call, target, window_id)
                _, _, extra = self._resolve(ctx, data, args.element)
                payload.update(extra)
            else:
                payload["pid"] = target.pid
            await call("scroll", payload)
            return {"app": target.name}

        return await self._run(args, ctx, body)


class DesktopDragTool(_DesktopActionTool[DragArgs]):
    name = "desktop_drag"
    description = "Arrastrar un elemento [N] de una ventana y soltarlo sobre otro elemento [M]."
    args_schema = DragArgs

    def risk(self, args: DragArgs, ctx: ToolContext) -> Sensitivity:
        obs = self._observation(ctx, args.app)
        target = obs.elements.get(args.to_element) if obs else None
        return "dangerous" if target is not None and is_dangerous_name(target.label) else "confirm"

    def summary(self, args: DragArgs, ctx: ToolContext) -> str:
        obs = self._observation(ctx, args.app)
        app = args.app or (obs.app if obs else "la app activa")
        return (
            f"Arrastrar {self._element_name(obs, args.from_element)} a "
            f"{self._element_name(obs, args.to_element)} en {app}"
        )

    async def execute(self, args: DragArgs, ctx: ToolContext) -> dict[str, Any]:
        async def body(call: CallFn) -> dict[str, Any]:
            target = await self._target_app(call, args.app, ctx)
            obs = OBSERVATIONS.get(ctx.session_id)
            window_id = obs.window_id if obs and obs.pid == target.pid else None
            data = await self._fresh_window(call, target, window_id)
            source, _, _ = self._resolve(ctx, data, args.from_element)
            dest, _, _ = self._resolve(ctx, data, args.to_element)
            frames = {
                row.get("element_index"): row.get("frame")
                for row in data.get("elements") or []
                if isinstance(row, dict)
            }
            bounds = data.get("window_bounds") or {}
            points = []
            for element in (source, dest):
                frame = frames.get(element.index)
                if not isinstance(frame, dict):
                    raise ToolError("No conozco la posición de esos elementos.")
                points.append(
                    (
                        float(frame["x"]) + float(frame["w"]) / 2,
                        float(frame["y"]) + float(frame["h"]) / 2,
                    )
                )
            payload: dict[str, Any] = {
                "pid": target.pid,
                "window_id": data["_window_id"],
                "from_x": points[0][0],
                "from_y": points[0][1],
                "to_x": points[1][0],
                "to_y": points[1][1],
            }
            width, height = bounds.get("width"), bounds.get("height")
            if isinstance(width, (int, float)) and isinstance(height, (int, float)):
                payload["coordinate_space"] = {"width": width, "height": height}
            await call("drag", payload)
            return {"app": target.name}

        return await self._run(args, ctx, body)


class DesktopWindowTool(_DesktopActionTool[WindowArgs]):
    name = "desktop_window"
    description = (
        "Manejar la ventana de una app del Mac: 'focus' (traerla al frente, cambiar de app), "
        "'move' (x,y), 'resize' (width,height) o 'minimize'."
    )
    args_schema = WindowArgs

    def summary(self, args: WindowArgs, ctx: ToolContext) -> str:
        obs = self._observation(ctx, args.app)
        app = args.app or (obs.app if obs else "la app activa")
        if args.action == "focus":
            return f"Traer {app} al frente"
        if args.action == "minimize":
            return f"Minimizar la ventana de {app}"
        if args.action == "move":
            return f"Mover la ventana de {app} a ({args.x}, {args.y})"
        return f"Cambiar el tamaño de la ventana de {app} a {args.width} x {args.height}"

    async def execute(self, args: WindowArgs, ctx: ToolContext) -> dict[str, Any]:
        if args.action == "move" and (args.x is None or args.y is None):
            raise ToolError("Para mover indique x e y.")
        if args.action == "resize" and (args.width is None or args.height is None):
            raise ToolError("Para cambiar el tamaño indique width y height.")

        async def body(call: CallFn) -> dict[str, Any]:
            target = await self._target_app(call, args.app, ctx)
            listed = _load_json(await call("list_windows", {"pid": target.pid}, structured=True))
            window_id = parse_window_id(json.dumps(listed)) if listed is not None else None
            if window_id is None:
                raise ToolError(f"'{target.name}' no tiene ventanas visibles.")
            if args.action == "focus":
                await call("bring_to_front", {"pid": target.pid, "window_id": window_id})
                return {"app": target.name}
            if args.action == "minimize":
                data = await self._fresh_window(call, target, window_id)
                button = next(
                    (
                        e
                        for e in parse_elements(data.get("elements"))
                        if e.subrole == "AXMinimizeButton"
                    ),
                    None,
                )
                if button is None:
                    raise ToolError("Esa ventana no tiene botón de minimizar.")
                await call("click", {"element_token": f"{data['snapshot_id']}:{button.index}"})
                return {"app": target.name}
            windows = listed.get("windows", []) if isinstance(listed, dict) else []
            current = next((w for w in windows if w.get("window_id") == window_id), {})
            bounds = current.get("bounds") or {}
            frame = {
                "x": args.x if args.x is not None else bounds.get("x", 0),
                "y": args.y if args.y is not None else bounds.get("y", 0),
                "width": args.width if args.width is not None else bounds.get("width", 800),
                "height": args.height if args.height is not None else bounds.get("height", 600),
            }
            await call("set_window_frame", {"pid": target.pid, "window_id": window_id, **frame})
            return {"app": target.name, "frame": frame}

        return await self._run(args, ctx, body)


class DesktopOpenAppTool(_DesktopActionTool[OpenAppArgs]):
    name = "desktop_open_app"
    description = "Abrir una app del Mac y traerla al frente (cualquiera salvo las bloqueadas)."
    args_schema = OpenAppArgs

    def summary(self, args: OpenAppArgs, ctx: ToolContext) -> str:
        del ctx
        return f"Abrir {args.name}"

    async def execute(self, args: OpenAppArgs, ctx: ToolContext) -> dict[str, Any]:
        self._check_app(args.name)

        async def body(call: CallFn) -> dict[str, Any]:
            data = _load_json(await call("list_apps", {}, structured=True))
            rows = data.get("apps", []) if isinstance(data, dict) else []
            installed = [
                DesktopApp(
                    str(r.get("name")), int(r.get("pid") or 0), str(r.get("bundle_id") or "")
                )
                for r in rows
                if isinstance(r, dict) and isinstance(r.get("name"), str)
            ]
            match = _pick_app(installed, args.name)
            if match is None:
                raise ToolError(f"No encuentro la app '{args.name}' instalada.")
            self._check_app(match.name, match.bundle_id)
            launch: dict[str, Any] = (
                {"bundle_id": match.bundle_id} if match.bundle_id else {"name": match.name}
            )
            result = _load_json(await call("launch_app", launch, structured=True))
            pid = result.get("pid") if isinstance(result, dict) else None
            if not isinstance(pid, int) or pid <= 0:
                running = _pick_app(
                    parse_apps(await call("list_apps", {}, structured=True)), match.name
                )
                pid = running.pid if running else None
            if isinstance(pid, int) and pid > 0:
                await call("bring_to_front", {"pid": pid})
            return {"app": match.name}

        return await self._run(args, ctx, body)


_ACTION_CLASSES: tuple[type[_DesktopActionTool[Any]], ...] = (
    DesktopClickTool,
    DesktopTypeTool,
    DesktopKeyTool,
    DesktopScrollTool,
    DesktopDragTool,
    DesktopWindowTool,
    DesktopOpenAppTool,
)


def build_desktop_action_tools(
    server: McpServerConfig,
    *,
    autonomy: Autonomy = "step",
    env_file: Path | None = None,
    log_path: Path | None = None,
) -> list[Tool[Any, Any]]:
    return [
        cls(server, autonomy=autonomy, env_file=env_file, log_path=log_path)
        for cls in _ACTION_CLASSES
    ]
