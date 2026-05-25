"""Tests for the `jarvis` CLI: confirmation provider + end-to-end run."""

from __future__ import annotations

import io
import secrets
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from pydantic import BaseModel
from typer.testing import CliRunner

from jarvis_core.cli import _run, app, make_cli_confirm
from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    ProviderHealth,
    Usage,
)
from jarvis_core.tools.base import Tool, ToolContext


class _Args(BaseModel):
    pass


class _DummyTool(Tool[_Args, str]):
    name = "dummy"
    description = "dummy"
    args_schema = _Args
    sensitivity = "confirm"

    async def execute(self, args: _Args, ctx: ToolContext) -> str:
        return "ran"


# ── cli_confirm ──────────────────────────────────────────────────────


@pytest.mark.parametrize("answer", ["y", "Y", "yes", "s", "si", "Sí"])
async def test_cli_confirm_accepts(answer: str) -> None:
    confirm = make_cli_confirm(
        stream_in=io.StringIO(answer + "\n"),
        stream_out=io.StringIO(),
    )
    granted = await confirm(_DummyTool(), _Args(), ToolContext())
    assert granted is True


@pytest.mark.parametrize("answer", ["n", "no", "", "q", "maybe"])
async def test_cli_confirm_rejects(answer: str) -> None:
    confirm = make_cli_confirm(
        stream_in=io.StringIO(answer + "\n"),
        stream_out=io.StringIO(),
    )
    granted = await confirm(_DummyTool(), _Args(), ToolContext())
    assert granted is False


async def test_cli_confirm_writes_prompt_to_out_stream() -> None:
    out = io.StringIO()
    confirm = make_cli_confirm(stream_in=io.StringIO("n\n"), stream_out=out)
    await confirm(_DummyTool(), _Args(), ToolContext())
    msg = out.getvalue()
    assert "dummy" in msg
    assert "confirm" in msg
    assert "y/N" in msg


# ── End-to-end CLI _run ─────────────────────────────────────────────
#
# We don't go all the way through `app()` because Typer would re-parse
# argv and we'd lose the ability to inject fakes at the right seams.
# `_run` is the orchestration core; testing it gives us the same
# coverage as a CliRunner invocation without the YAML registry boot.


class _FakeProvider(LLMProvider):
    def __init__(self, name: str, *, content: str = "señor, listo.") -> None:
        super().__init__(name=name, default_model=f"{name}-model")
        self._content = content

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        # Classifier prompt → emit valid JSON.
        if messages and "classifier" in messages[0].content.lower():
            return ChatResponse(
                content='{"difficulty":"trivial","sensitivity":"technical-public",'
                '"rationale":"saludo"}',
                model=model or self.default_model,
                provider=self.name,
                usage=Usage(prompt_tokens=10, completion_tokens=10),
            )
        return ChatResponse(
            content=self._content,
            model=model or self.default_model,
            provider=self.name,
            usage=Usage(prompt_tokens=20, completion_tokens=8),
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True)

    async def aclose(self) -> None:
        return None


@pytest.fixture
def repo_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Build a minimal repo: data dir, config files, and a master key."""
    data = tmp_path / "data"
    data.mkdir()
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "providers.yaml").write_text(
        """
providers:
  local:
    kind: ollama
    base_url: http://localhost:11434
    default_model: tiny
default: local
""".strip(),
        encoding="utf-8",
    )
    (cfg / "router.yaml").write_text(
        """
classifier:
  provider: local
  model: tiny
providers:
  local:
    is_local: true
    zero_retention: true
    cost_per_1m_tokens: 0
budget:
  daily_token_cap: null
matrix:
  trivial:
    technical-public: [local]
    personal-sensitive: [local]
    biometric: [local]
  standard:
    technical-public: [local]
    personal-sensitive: [local]
    biometric: [local]
  hard:
    technical-public: [local]
    personal-sensitive: [local]
    biometric: [local]
""".strip(),
        encoding="utf-8",
    )

    monkeypatch.setenv("JARVIS_MASTER_KEY", secrets.token_urlsafe(48))
    monkeypatch.setenv("JARVIS_DATA_DIR", str(data))
    monkeypatch.setenv("JARVIS_DATABASE_URL", f"sqlite+aiosqlite:///{data}/jarvis.db")
    monkeypatch.setenv("JARVIS_LANCEDB_PATH", str(data / "lancedb"))

    # Drop the cached settings so the new env is picked up.
    from jarvis_core.config import get_settings

    get_settings.cache_clear()

    return tmp_path


@pytest_asyncio.fixture
async def fake_registry(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    """Replace `load_registry` so the CLI doesn't try to talk to Ollama."""
    from jarvis_core import cli as cli_mod

    fake = _FakeProvider("local", content="al tiro, señor.")

    class _StubRegistry:
        def __init__(self) -> None:
            self._cache = {"local": fake}

        def get(self, name: str | None = None) -> LLMProvider:
            return self._cache["local"]

        async def aclose(self) -> None:
            return None

    def _stub_load(path: Path, *, env: dict[str, str] | None = None) -> _StubRegistry:  # type: ignore[unused-ignore]
        del path, env
        return _StubRegistry()

    monkeypatch.setattr(cli_mod, "load_registry", _stub_load)
    yield


async def test_run_smoke_prints_assistant_reply(
    repo_layout: Path,
    fake_registry: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = await _run(
        text="hola Jarvis",
        session_id=None,
        use_bridge=False,
        consent_granted=False,
        timezone="America/Santiago",
        config_providers=str(repo_layout / "config" / "providers.yaml"),
        config_router=str(repo_layout / "config" / "router.yaml"),
    )
    assert code == 0
    out = capsys.readouterr()
    assert "al tiro, señor." in out.out
    assert "session=" in out.err
    assert "provider=local" in out.err


async def test_run_fails_without_master_key(
    repo_layout: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A missing master key must be a clear, early failure.

    pydantic-settings will read `.env` at the repo root if it exists, so we
    can't reliably scrub the key via env vars alone in dev environments.
    Patching `get_settings` is the deterministic path.
    """
    from jarvis_core import cli as cli_mod
    from jarvis_core.config import Settings

    # Construct via model_construct so pydantic-settings does NOT fall back to
    # the repo's real .env (which contains a master key). model_construct
    # skips validation and source loading entirely.
    no_key = Settings.model_construct(
        host="127.0.0.1",
        port=8765,
        log_level="INFO",
        strict_local_for_personal=True,
        master_key=None,
        device_pairing_secret=None,
        data_dir=repo_layout / "data",
        database_url=f"sqlite+aiosqlite:///{repo_layout}/data/jarvis.db",
        lancedb_path=repo_layout / "data" / "lancedb",
        ollama_base_url="http://localhost:11434",
        anthropic_api_key=None,
        openai_api_key=None,
        openrouter_api_key=None,
        deepseek_api_key=None,
        nvidia_nim_api_key=None,
        google_api_key=None,
    )
    monkeypatch.setattr(cli_mod, "get_settings", lambda: no_key)

    code = await _run(
        text="hola",
        session_id=None,
        use_bridge=False,
        consent_granted=False,
        timezone=None,
        config_providers=str(repo_layout / "config" / "providers.yaml"),
        config_router=str(repo_layout / "config" / "router.yaml"),
    )
    assert code == 2
    err = capsys.readouterr().err
    assert "JARVIS_MASTER_KEY" in err


def test_typer_app_help_lists_chat_command() -> None:
    """Smoke: the Typer app boots and exposes the command surface."""
    runner = CliRunner()
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "chat" in result.output or "TEXT" in result.output


def test_google_auth_is_a_subcommand_not_chat() -> None:
    """Regression: `jarvis google-auth` must run the command, not be treated
    as a chat message. The shorthand router in main() derives its subcommand
    set from the registered commands, so a new command can never drift out of
    it (this is what broke google-auth the first time)."""
    derived = {
        (ci.name or ci.callback.__name__.replace("_", "-"))
        for ci in app.registered_commands
        if ci.callback is not None
    }
    assert {"chat", "ingest", "google-auth"} <= derived
    # And the command itself is reachable.
    result = CliRunner().invoke(app, ["google-auth", "--help"])
    assert result.exit_code == 0
    assert "OAuth" in result.output
