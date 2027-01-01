"""Tests for desktop action tools (phase A1) with a fake Cua Driver."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from jarvis_core.mcp_client import McpServerConfig
from jarvis_core.tools.base import (
    Tool,
    ToolConsentDeniedError,
    ToolContext,
    ToolError,
)
from jarvis_core.tools.builtins import desktop_actions
from jarvis_core.tools.builtins.desktop_actions import (
    DESKTOP_ACTION_TOOLS,
    ClickArgs,
    DesktopClickTool,
    DesktopKeyTool,
    DesktopOpenAppTool,
    DesktopTypeTool,
    DesktopWindowTool,
    KeyArgs,
    OpenAppArgs,
    TypeArgs,
    WindowArgs,
    parse_keys,
)
from jarvis_core.tools.builtins.desktop_state import (
    GUARD,
    OBSERVATIONS,
    Element,
    Observation,
    is_stop_command,
    parse_elements,
    touches_secret_files,
)
from jarvis_core.tools.dispatcher import ToolDispatcher
from jarvis_core.tools.session_consent import SessionConsentCache

SERVER = McpServerConfig(name="desktop", command=("/bin/true",), timeout_seconds=5.0)
CTX = ToolContext(session_id="s1")

APPS_JSON = json.dumps(
    {
        "apps": [
            {
                "name": "Notes",
                "pid": 10,
                "bundle_id": "com.apple.Notes",
                "active": True,
                "running": True,
            },
            {
                "name": "Terminal",
                "pid": 11,
                "bundle_id": "com.apple.Terminal",
                "running": True,
            },
            {
                "name": "WhatsApp",
                "pid": 12,
                "bundle_id": "net.whatsapp.WhatsApp",
                "running": True,
            },
        ]
    }
)

TERMINAL_APPS_JSON = json.dumps(
    {
        "apps": [
            {"name": "Notes", "pid": 10, "bundle_id": "com.apple.Notes"},
            {
                "name": "Terminal",
                "pid": 11,
                "bundle_id": "com.apple.Terminal",
                "active": True,
            },
        ]
    }
)

WINDOWS_JSON = json.dumps(
    {
        "windows": [
            {
                "window_id": 77,
                "pid": 10,
                "layer": 0,
                "z_index": 3,
                "is_on_screen": True,
                "bounds": {"x": 0, "y": 0, "width": 800, "height": 600},
            }
        ]
    }
)

ELEMENTS = [
    {"element_index": 3, "role": "AXButton", "label": "Nueva nota"},
    {"element_index": 4, "role": "AXButton", "label": "Enviar"},
    {"element_index": 5, "role": "AXSecureTextField", "label": "Contraseña"},
    {"element_index": 6, "role": "AXTextArea", "label": "cuerpo"},
    {"element_index": 7, "role": "AXButton", "subrole": "AXMinimizeButton"},
]

WINDOW_STATE_JSON = json.dumps(
    {
        "snapshot_id": "s1",
        "ui_tree_revision": 5,
        "window_title": "Nota",
        "window_bounds": {"width": 800, "height": 600},
        "elements": ELEMENTS,
    }
)

DEFAULT_RESPONSES: dict[str, str] = {
    "list_apps": APPS_JSON,
    "list_windows": WINDOWS_JSON,
    "get_window_state": WINDOW_STATE_JSON,
    "launch_app": json.dumps({"pid": 42}),
}

Response = str | list[str] | Callable[[dict[str, Any]], str]


def _window_state(
    *,
    title: str = "Nota",
    elements: list[dict[str, Any]] | None = None,
) -> str:
    data: dict[str, Any] = {
        "snapshot_id": "s1",
        "ui_tree_revision": 5,
        "window_title": title,
        "window_bounds": {"width": 800, "height": 600},
        "elements": ELEMENTS if elements is None else elements,
    }
    return json.dumps(data)


def _base_elements() -> dict[int, Element]:
    return {e.index: e for e in parse_elements(ELEMENTS)}


def _seed_observation(
    session_id: str = "s1",
    *,
    app: str = "Notes",
    bundle_id: str = "com.apple.Notes",
    pid: int = 10,
    window_id: int = 77,
    window_title: str = "Nota",
    elements: dict[int, Element] | None = None,
) -> Observation:
    obs = Observation(
        app=app,
        bundle_id=bundle_id,
        pid=pid,
        window_id=window_id,
        window_title=window_title,
        elements=_base_elements() if elements is None else elements,
    )
    OBSERVATIONS.put(session_id, obs)
    return obs


def _install_driver(
    monkeypatch: pytest.MonkeyPatch,
    responses: dict[str, Response] | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    calls: list[tuple[str, dict[str, Any]]] = []
    table: dict[str, Response] = dict(DEFAULT_RESPONSES)
    table.update(responses or {})

    @asynccontextmanager
    async def fake_mcp_session(
        *args: Any, **kwargs: Any
    ) -> AsyncIterator[Callable[..., Awaitable[str]]]:
        async def call(tool: str, arguments: dict[str, Any], *, structured: bool = False) -> str:
            del structured
            calls.append((tool, dict(arguments)))
            response = table.get(tool, "{}")
            if callable(response):
                return response(arguments)
            if isinstance(response, list):
                return response.pop(0)
            return response

        yield call

    monkeypatch.setattr(desktop_actions, "mcp_session", fake_mcp_session)
    return calls


@pytest.fixture(autouse=True)
def _reset_desktop_state() -> Iterator[None]:
    OBSERVATIONS.clear()
    GUARD.reset()
    yield
    OBSERVATIONS.clear()
    GUARD.reset()


def _action_calls(calls: list[tuple[str, dict[str, Any]]]) -> list[tuple[str, dict[str, Any]]]:
    return [(tool, args) for tool, args in calls if tool in DESKTOP_ACTION_TOOLS]


# 1. Click on a fresh element.
async def test_click_on_element_uses_fresh_token_and_revision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_observation()
    calls = _install_driver(monkeypatch)
    tool = DesktopClickTool(SERVER)

    result = await tool.execute(ClickArgs(element=3), CTX)

    assert [name for name, _ in calls] == ["list_apps", "get_window_state", "click"]
    assert calls[1][1]["pid"] == 10
    assert calls[1][1]["window_id"] == 77
    click_args = calls[2][1]
    assert click_args["element_token"] == "s1:3"
    assert click_args["ui_tree_revision"] == 5
    assert click_args["button"] == "left"
    assert click_args["count"] == 1
    assert isinstance(result["ms"], int)
    assert result["app"] == "Notes"


# 2. Element gone from the fresh tree.
async def test_click_stale_element_refused_without_click(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_observation()
    fresh = _window_state(elements=[{"element_index": 4, "role": "AXButton", "label": "Enviar"}])
    calls = _install_driver(monkeypatch, {"get_window_state": fresh})
    tool = DesktopClickTool(SERVER)

    with pytest.raises(ToolError):
        await tool.execute(ClickArgs(element=3), CTX)

    assert "click" not in [name for name, _ in calls]
    assert _action_calls(calls) == []


# 3. Same element at a different index.
async def test_click_follows_moved_element_to_new_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_observation()
    fresh = _window_state(
        elements=[
            {"element_index": 9, "role": "AXButton", "label": "Nueva nota"},
            {"element_index": 4, "role": "AXButton", "label": "Enviar"},
        ]
    )
    calls = _install_driver(monkeypatch, {"get_window_state": fresh})
    tool = DesktopClickTool(SERVER)

    await tool.execute(ClickArgs(element=3), CTX)

    click_call = next(args for name, args in calls if name == "click")
    assert click_call["element_token"] == "s1:9"
    assert click_call["ui_tree_revision"] == 5


# 4. Secure field.
async def test_click_secure_field_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _seed_observation()
    calls = _install_driver(monkeypatch)
    tool = DesktopClickTool(SERVER)

    with pytest.raises(ToolError) as exc_info:
        await tool.execute(ClickArgs(element=5), CTX)

    assert "contraseña" in str(exc_info.value).lower()
    assert "click" not in [name for name, _ in calls]
    assert "type_text" not in [name for name, _ in calls]
    assert _action_calls(calls) == []


# 5. Blocked app by argument and by last observation.
async def test_click_blocked_app_by_argument_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_observation()
    calls = _install_driver(monkeypatch)
    tool = DesktopClickTool(SERVER)

    with pytest.raises(ToolError, match="Por privacidad"):
        await tool.execute(ClickArgs(element=3, app="WhatsApp"), CTX)

    assert [name for name, _ in calls] == ["list_apps"]
    assert _action_calls(calls) == []


async def test_click_blocked_app_from_last_observation_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_observation(
        app="WhatsApp",
        bundle_id="net.whatsapp.WhatsApp",
        pid=12,
    )
    calls = _install_driver(monkeypatch)
    tool = DesktopClickTool(SERVER)

    with pytest.raises(ToolError, match="Por privacidad"):
        await tool.execute(ClickArgs(element=3), CTX)

    assert [name for name, _ in calls] == ["list_apps"]
    assert _action_calls(calls) == []


# 6. Risk and sensitivity rules.
def test_sensitivity_rules() -> None:
    _seed_observation()
    step_click = DesktopClickTool(SERVER, autonomy="step")
    auto_click = DesktopClickTool(SERVER, autonomy="autonomous")
    enviar = ClickArgs(element=4)
    nueva = ClickArgs(element=3)
    coords = ClickArgs(x=10, y=20)

    assert step_click.risk(enviar, CTX) == "dangerous"
    assert step_click.sensitivity_for(enviar, CTX) == "dangerous"
    assert auto_click.sensitivity_for(enviar, CTX) == "dangerous"
    assert step_click.risk(nueva, CTX) == "confirm"
    assert step_click.sensitivity_for(nueva, CTX) == "confirm"
    assert auto_click.sensitivity_for(nueva, CTX) == "safe"
    assert step_click.sensitivity_for(coords, CTX) == "dangerous"
    assert auto_click.sensitivity_for(coords, CTX) == "dangerous"

    step_key = DesktopKeyTool(SERVER, autonomy="step")
    auto_key = DesktopKeyTool(SERVER, autonomy="autonomous")
    for shortcut in ("cmd+q", "return", "cmd+shift+delete"):
        args = KeyArgs(keys=shortcut)
        assert step_key.risk(args, CTX) == "dangerous"
        assert step_key.sensitivity_for(args, CTX) == "dangerous"
        assert auto_key.sensitivity_for(args, CTX) == "dangerous"
    tab_args = KeyArgs(keys="cmd+tab")
    assert step_key.risk(tab_args, CTX) == "confirm"
    assert step_key.sensitivity_for(tab_args, CTX) == "confirm"
    assert auto_key.sensitivity_for(tab_args, CTX) == "safe"

    step_type = DesktopTypeTool(SERVER, autonomy="step")
    auto_type = DesktopTypeTool(SERVER, autonomy="autonomous")
    newline = TypeArgs(text="hola\nmundo")
    assert step_type.risk(newline, CTX) == "dangerous"
    assert step_type.sensitivity_for(newline, CTX) == "dangerous"
    assert auto_type.sensitivity_for(newline, CTX) == "dangerous"


# 7. describe_call summaries.
def test_describe_call_click_and_masked_type() -> None:
    _seed_observation()
    click = DesktopClickTool(SERVER)
    desc = click.describe_call(ClickArgs(element=4), CTX)
    assert desc is not None
    assert "'Enviar'" in desc
    assert "⚠️" in desc

    secret = "ghp_" + "a" * 30
    type_tool = DesktopTypeTool(SERVER)
    summary = type_tool.describe_call(TypeArgs(text=secret), CTX)
    assert summary is not None
    assert secret not in summary
    assert "[SECRETO]" in summary


# 8. desktop_type privacy and targeting.
@pytest.mark.parametrize(
    "secret",
    ["ghp_" + "a" * 30, "sk-proj-" + "b" * 24],
)
async def test_type_refuses_secret_before_any_driver_call(
    monkeypatch: pytest.MonkeyPatch,
    secret: str,
) -> None:
    _seed_observation()
    calls = _install_driver(monkeypatch)
    tool = DesktopTypeTool(SERVER)

    with pytest.raises(ToolError):
        await tool.execute(TypeArgs(text=secret), CTX)

    assert calls == []


async def test_type_refuses_terminal_target(monkeypatch: pytest.MonkeyPatch) -> None:
    _seed_observation()
    calls = _install_driver(monkeypatch)
    tool = DesktopTypeTool(SERVER)

    with pytest.raises(ToolError) as exc_info:
        await tool.execute(TypeArgs(text="hola", app="Terminal"), CTX)

    assert "Terminal" in str(exc_info.value)
    assert [name for name, _ in calls] == []
    assert _action_calls(calls) == []


async def test_type_without_element_refused_when_window_has_secure_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_observation()
    calls = _install_driver(monkeypatch)
    tool = DesktopTypeTool(SERVER)

    with pytest.raises(ToolError) as exc_info:
        await tool.execute(TypeArgs(text="hola"), CTX)

    assert "contraseña" in str(exc_info.value).lower()
    assert _action_calls(calls) == []


async def test_type_into_element_uses_fresh_token(monkeypatch: pytest.MonkeyPatch) -> None:
    _seed_observation()
    calls = _install_driver(monkeypatch)
    tool = DesktopTypeTool(SERVER)

    result = await tool.execute(TypeArgs(text="hola mundo", element=6), CTX)

    type_call = next(args for name, args in calls if name == "type_text")
    assert type_call["element_token"] == "s1:6"
    assert type_call["text"] == "hola mundo"
    assert type_call["literal"] is True
    assert type_call["ui_tree_revision"] == 5
    assert isinstance(result["ms"], int)


# 9. desktop_key: scope, parsing, validation and Terminal rules.
async def test_key_without_app_uses_desktop_scope_and_parses_shortcut(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _install_driver(monkeypatch)
    tool = DesktopKeyTool(SERVER)

    await tool.execute(KeyArgs(keys="cmd+shift+N"), CTX)

    assert parse_keys("cmd+shift+N") == (["cmd", "shift"], "n")
    press = next(args for name, args in calls if name == "press_key")
    assert press == {"key": "n", "modifiers": ["cmd", "shift"], "scope": "desktop"}


def test_key_invalid_modifier_rejected_by_schema() -> None:
    with pytest.raises(ValidationError):
        KeyArgs(keys="hyper+x")


async def test_key_terminal_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _install_driver(monkeypatch, {"list_apps": TERMINAL_APPS_JSON})
    tool = DesktopKeyTool(SERVER)

    with pytest.raises(ToolError):
        await tool.execute(KeyArgs(keys="a"), CTX)
    assert [name for name, _ in calls] == ["list_apps"]
    assert _action_calls(calls) == []

    calls.clear()
    await tool.execute(KeyArgs(keys="cmd+tab"), CTX)
    assert [name for name, _ in calls] == ["list_apps", "press_key"]
    assert calls[1][1] == {"key": "tab", "modifiers": ["cmd"], "scope": "desktop"}


# 10. desktop_window focus, minimize and move.
async def test_window_focus_minimize_and_move(monkeypatch: pytest.MonkeyPatch) -> None:
    _seed_observation()
    calls = _install_driver(monkeypatch)
    tool = DesktopWindowTool(SERVER)

    await tool.execute(WindowArgs(action="focus", app="Notes"), CTX)
    assert [name for name, _ in calls] == ["list_apps", "list_windows", "bring_to_front"]
    assert calls[2][1] == {"pid": 10, "window_id": 77}

    calls.clear()
    await tool.execute(WindowArgs(action="minimize", app="Notes"), CTX)
    assert [name for name, _ in calls] == [
        "list_apps",
        "list_windows",
        "get_window_state",
        "click",
    ]
    assert calls[3][1] == {"element_token": "s1:7"}

    calls.clear()
    result = await tool.execute(WindowArgs(action="move", app="Notes", x=10, y=20), CTX)
    assert [name for name, _ in calls] == ["list_apps", "list_windows", "set_window_frame"]
    assert calls[2][1] == {
        "pid": 10,
        "window_id": 77,
        "x": 10,
        "y": 20,
        "width": 800,
        "height": 600,
    }
    assert result["frame"] == {"x": 10, "y": 20, "width": 800, "height": 600}


# 11. desktop_open_app.
async def test_open_app_launches_and_brings_to_front(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _install_driver(monkeypatch)
    tool = DesktopOpenAppTool(SERVER)

    result = await tool.execute(OpenAppArgs(name="Notes"), CTX)

    assert [name for name, _ in calls] == ["list_apps", "launch_app", "bring_to_front"]
    assert calls[1][1] == {"bundle_id": "com.apple.Notes"}
    assert calls[2][1] == {"pid": 42}
    assert result["app"] == "Notes"


async def test_open_app_refuses_blocked_app_before_any_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _install_driver(monkeypatch)
    tool = DesktopOpenAppTool(SERVER)

    with pytest.raises(ToolError, match="Por privacidad"):
        await tool.execute(OpenAppArgs(name="1Password"), CTX)

    assert calls == []


# 12. Windows whose titles name secrets files.
@pytest.mark.parametrize("title", ["~/.ssh", ".env"])
async def test_click_refused_when_window_title_names_secret_file(
    monkeypatch: pytest.MonkeyPatch,
    title: str,
) -> None:
    _seed_observation()
    fresh = _window_state(title=title)
    calls = _install_driver(monkeypatch, {"get_window_state": fresh})
    tool = DesktopClickTool(SERVER)

    with pytest.raises(ToolError):
        await tool.execute(ClickArgs(element=3), CTX)

    assert _action_calls(calls) == []


# 13. GUARD step budget, halt and stop command matching.
async def test_guard_step_budget_halts_actions_until_owner_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_observation()
    for _ in range(GUARD.max_steps):
        assert GUARD.check_and_count("s1") is None
    calls = _install_driver(monkeypatch)
    tool = DesktopClickTool(SERVER)

    with pytest.raises(ToolError):
        await tool.execute(ClickArgs(element=3), CTX)
    assert calls == []

    assert GUARD.on_owner_turn("s1", "hola") is False
    assert GUARD.check_and_count("s1") is None


@pytest.mark.parametrize("phrase", ["Jarvis, para", "para", "detente", "stop"])
async def test_guard_stop_command_halts_until_normal_owner_turn(
    monkeypatch: pytest.MonkeyPatch,
    phrase: str,
) -> None:
    _seed_observation()
    assert GUARD.on_owner_turn("s1", phrase) is True
    calls = _install_driver(monkeypatch)
    tool = DesktopClickTool(SERVER)

    with pytest.raises(ToolError):
        await tool.execute(ClickArgs(element=3), CTX)
    assert calls == []

    assert GUARD.on_owner_turn("s1", "sigue con lo mio") is False
    assert GUARD.check_and_count("s1") is None


def test_is_stop_command_requires_exact_command() -> None:
    assert is_stop_command("para de escribir eso") is False


# 14. Dispatcher integration: gate, per-call consent and autonomy modes.
async def test_dispatcher_step_mode_asks_on_every_click_despite_session_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_observation()
    _install_driver(monkeypatch)
    asked: list[tuple[str, dict[str, Any]]] = []

    async def provider(tool: Tool[Any, Any], args: BaseModel, ctx: ToolContext) -> bool:
        del args
        asked.append((tool.name, dict(ctx.extras)))
        return True

    dispatcher = ToolDispatcher(confirmation_provider=SessionConsentCache().wrap(provider))
    dispatcher.register(DesktopClickTool(SERVER, autonomy="step"))
    ctx = ToolContext(session_id="s1")

    await dispatcher.dispatch("desktop_click", {"element": 3}, ctx)
    await dispatcher.dispatch("desktop_click", {"element": 3}, ctx)

    assert len(asked) == 2
    for tool_name, extras in asked:
        assert tool_name == "desktop_click"
        assert extras["confirm_sensitivity"] == "confirm"
        assert "Nueva nota" in extras["confirm_summary"]
    assert ctx.extras["confirm_sensitivity"] == "confirm"
    assert "Nueva nota" in ctx.extras["confirm_summary"]


async def test_dispatcher_autonomous_mode_skips_confirm_but_asks_for_dangerous(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_observation()
    _install_driver(monkeypatch)
    asked: list[tuple[str, dict[str, Any]]] = []

    async def provider(tool: Tool[Any, Any], args: BaseModel, ctx: ToolContext) -> bool:
        del args
        asked.append((tool.name, dict(ctx.extras)))
        return True

    dispatcher = ToolDispatcher(confirmation_provider=provider)
    dispatcher.register(DesktopClickTool(SERVER, autonomy="autonomous"))

    await dispatcher.dispatch("desktop_click", {"element": 3}, ToolContext(session_id="s1"))
    assert asked == []

    await dispatcher.dispatch("desktop_click", {"element": 4}, ToolContext(session_id="s1"))
    assert len(asked) == 1
    assert asked[0][1]["confirm_sensitivity"] == "dangerous"
    assert "Enviar" in asked[0][1]["confirm_summary"]


async def test_dispatcher_denied_provider_blocks_action(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _seed_observation()
    calls = _install_driver(monkeypatch)

    async def deny(tool: Tool[Any, Any], args: BaseModel, ctx: ToolContext) -> bool:
        del tool, args, ctx
        return False

    dispatcher = ToolDispatcher(confirmation_provider=deny)
    dispatcher.register(DesktopClickTool(SERVER, autonomy="step"))

    with pytest.raises(ToolConsentDeniedError):
        await dispatcher.dispatch("desktop_click", {"element": 3}, ToolContext(session_id="s1"))

    assert "click" not in [name for name, _ in calls]
    assert calls == []


# 15. Action log writes only masked summaries and status.
async def test_action_log_has_no_secret_and_logs_ok_click(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _seed_observation()
    calls = _install_driver(monkeypatch)
    log_path = tmp_path / "log.jsonl"
    secret_text = "export MY_TOKEN=abc123456789"
    type_tool = DesktopTypeTool(SERVER, log_path=log_path)

    with pytest.raises(ToolError):
        await type_tool.execute(TypeArgs(text=secret_text), CTX)
    assert calls == []
    if log_path.exists():
        assert "abc123456789" not in log_path.read_text(encoding="utf-8")

    click_tool = DesktopClickTool(SERVER, log_path=log_path)
    await click_tool.execute(ClickArgs(element=3), CTX)

    raw = log_path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["status"] == "ok"
    assert entry["tool"] == "desktop_click"
    assert "abc123456789" not in raw
    assert "MY_TOKEN" not in raw


# 16. touches_secret_files matching.
@pytest.mark.parametrize(
    "text",
    ["/Users/x/.env", "~/.ssh", "secrets/foo", "id_ed25519", "key.pem"],
)
def test_touches_secret_files_true(text: str) -> None:
    assert touches_secret_files(text) is True


@pytest.mark.parametrize("text", ["Notas", "environment.md", "Secretaría"])
def test_touches_secret_files_false(text: str) -> None:
    assert touches_secret_files(text) is False


@pytest.mark.parametrize("autonomy", ["step", "autonomous"])
@pytest.mark.parametrize(
    ("tool_cls", "args"),
    [
        (DesktopTypeTool, {"text": "ghp_" + "a" * 36}),
        (DesktopTypeTool, {"text": "ls", "app": "Terminal"}),
        (DesktopClickTool, {"element": 3, "app": "WhatsApp"}),
    ],
)
async def test_privacy_refusals_happen_before_the_owner_is_asked(
    monkeypatch: pytest.MonkeyPatch,
    autonomy: str,
    tool_cls: type[Any],
    args: dict[str, Any],
) -> None:
    _seed_observation()
    calls = _install_driver(monkeypatch)
    asked: list[str] = []

    async def provider(tool: Tool[Any, Any], a: BaseModel, ctx: ToolContext) -> bool:
        del a, ctx
        asked.append(tool.name)
        return True

    dispatcher = ToolDispatcher(confirmation_provider=provider)
    tool = tool_cls(SERVER, autonomy=autonomy)
    dispatcher.register(tool)

    with pytest.raises(ToolError):
        await dispatcher.dispatch(tool.name, args, ToolContext(session_id="s1"))

    assert asked == []
    assert _action_calls(calls) == []
