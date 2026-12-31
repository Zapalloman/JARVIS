from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

import jarvis_terminal.main as main_module
from jarvis_terminal.pairing import HubPaths, PairingError

REMOTE_ERROR = "Para un Hub remoto empareja con `jarvis pair` y pasa --token."


class FakeTerminal:
    def __init__(
        self,
        client_factory: Any,
        on_auth_rejected: Any = None,
    ) -> None:
        self.client_factory = client_factory
        self.on_auth_rejected = on_auth_rejected
        self.ran = False

    def run(self) -> None:
        self.ran = True


async def _unexpected(*args: Any, **kwargs: Any) -> str:
    raise AssertionError("should not be called")


def test_remote_hub_without_token_exits_before_reading_or_creating_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    local_hub = HubPaths(data_dir=tmp_path, base_url="http://127.0.0.1:8765")
    token_path = local_hub.token_path
    token_path.write_text("saved-token")
    calls: list[str] = []

    def fake_default_hub() -> HubPaths:
        return local_hub

    def fake_load_token(hub: HubPaths) -> str | None:
        calls.append("load_token")
        raise AssertionError("token must not be read")

    def fake_forget_token(hub: HubPaths) -> None:
        calls.append("forget_token")
        raise AssertionError("token must not be touched")

    async def fake_ensure_token(*args: Any, **kwargs: Any) -> str:
        calls.append("ensure_token")
        raise AssertionError("pairing must not run")

    async def fake_pair_locally(*args: Any, **kwargs: Any) -> str:
        calls.append("pair_locally")
        raise AssertionError("pairing must not run")

    monkeypatch.setattr(main_module.pairing, "default_hub", fake_default_hub)
    monkeypatch.setattr(main_module.pairing, "load_token", fake_load_token)
    monkeypatch.setattr(main_module.pairing, "forget_token", fake_forget_token)
    monkeypatch.setattr(main_module.pairing, "ensure_token", fake_ensure_token)
    monkeypatch.setattr(main_module.pairing, "pair_locally", fake_pair_locally)
    monkeypatch.setattr(main_module, "JarvisTerminal", FakeTerminal)

    with pytest.raises(SystemExit) as exc_info:
        main_module.main(["--url", "http://192.168.1.5:8765"])

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert captured.err.strip() == REMOTE_ERROR
    assert calls == []
    assert token_path.read_text() == "saved-token"
    assert not (tmp_path / "pairing_code.json").exists()


def test_local_hub_pairs_and_reauth_lets_pairing_error_propagate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    local_hub = HubPaths(data_dir=tmp_path, base_url="http://127.0.0.1:8765")
    monkeypatch.setattr(main_module.pairing, "default_hub", lambda: local_hub)
    captured_terminals: list[FakeTerminal] = []

    def capture_terminal(client_factory: Any, on_auth_rejected: Any = None) -> FakeTerminal:
        terminal = FakeTerminal(client_factory, on_auth_rejected)
        captured_terminals.append(terminal)
        return terminal

    async def token_ok(*args: Any, **kwargs: Any) -> str:
        return "tok1"

    monkeypatch.setattr(main_module.pairing, "ensure_token", token_ok)
    monkeypatch.setattr(main_module, "JarvisTerminal", capture_terminal)
    main_module.main([])
    terminal = captured_terminals[0]
    assert terminal.ran is True
    assert terminal.on_auth_rejected is not None

    forgotten: list[HubPaths] = []
    monkeypatch.setattr(main_module.pairing, "forget_token", lambda hub: forgotten.append(hub))

    async def fail_pairing(hub: HubPaths) -> str:
        raise PairingError("core caído")

    monkeypatch.setattr(main_module.pairing, "pair_locally", fail_pairing)
    with pytest.raises(PairingError, match="core caído"):
        asyncio.run(terminal.on_auth_rejected())
    assert forgotten == [local_hub]
    assert capsys.readouterr().err == ""
