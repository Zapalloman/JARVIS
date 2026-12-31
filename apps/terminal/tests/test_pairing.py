from __future__ import annotations

import json
import stat
from pathlib import Path

import httpx
import pytest
from jarvis_core.gateway.devices import PairingCodes

from jarvis_terminal.pairing import (
    HubPaths,
    PairingError,
    ensure_token,
    forget_token,
    is_loopback,
    load_token,
    pair_locally,
)


def _hub(tmp_path: Path, url: str = "http://127.0.0.1:8765") -> HubPaths:
    return HubPaths(data_dir=tmp_path, base_url=url)


def _fake_core(hub: HubPaths, calls: list[dict[str, object]]) -> httpx.AsyncClient:
    """Redeems the code exactly like the real /v1/pair (same PairingCodes file)."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        if not PairingCodes(hub.data_dir / "pairing_code.json").redeem(body["code"]):
            return httpx.Response(401, json={"detail": "bad code"})
        return httpx.Response(201, json={"device_id": "abc", "token": "jrv_secret"})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://127.0.0.1:8765", True),
        ("http://localhost:8765", True),
        ("http://[::1]:8765", True),
        ("http://192.168.1.5:8765", False),
        ("http://arch.example.net:8765", False),
    ],
)
def test_is_loopback(url: str, expected: bool) -> None:
    assert is_loopback(url) is expected


async def test_pair_locally_redeems_code_and_saves_private_token(tmp_path: Path) -> None:
    hub = _hub(tmp_path)
    calls: list[dict[str, object]] = []
    async with _fake_core(hub, calls) as client:
        token = await pair_locally(hub, client=client)
    assert token == "jrv_secret"
    assert load_token(hub) == "jrv_secret"
    assert stat.S_IMODE(hub.token_path.stat().st_mode) == 0o600
    assert str(calls[0]["name"]).startswith("terminal (")
    # Code was single use: the pending file is gone.
    assert not (tmp_path / "pairing_code.json").exists()


async def test_remote_hub_is_refused_before_any_request(tmp_path: Path) -> None:
    hub = _hub(tmp_path, "http://192.168.1.5:8765")
    calls: list[dict[str, object]] = []
    async with _fake_core(hub, calls) as client:
        with pytest.raises(PairingError, match="this machine"):
            await pair_locally(hub, client=client)
    assert calls == []
    assert not (tmp_path / "pairing_code.json").exists()


async def test_core_refusal_saves_nothing(tmp_path: Path) -> None:
    hub = _hub(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"detail": "no"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(PairingError, match="401"):
            await pair_locally(hub, client=client)
    assert load_token(hub) is None


async def test_core_down_is_a_pairing_error(tmp_path: Path) -> None:
    hub = _hub(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(PairingError, match="not reachable"):
            await pair_locally(hub, client=client)


async def test_ensure_token_reuses_saved_token(tmp_path: Path) -> None:
    hub = _hub(tmp_path)
    hub.token_path.write_text("jrv_saved\n")
    calls: list[dict[str, object]] = []
    async with _fake_core(hub, calls) as client:
        assert await ensure_token(hub, client=client) == "jrv_saved"
    assert calls == []


async def test_default_http_client_ignores_proxy_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import jarvis_terminal.pairing as pairing_module

    hub = _hub(tmp_path)
    captured: dict[str, object] = {}

    class FakeAsyncClient:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)

        async def post(self, url: str, json: dict[str, object]) -> httpx.Response:
            return httpx.Response(
                201,
                json={"device_id": "abc", "token": "jrv_secret"},
                request=httpx.Request("POST", url),
            )

        async def aclose(self) -> None:
            pass

    monkeypatch.setattr(pairing_module.httpx, "AsyncClient", FakeAsyncClient)
    token = await pairing_module.pair_locally(hub)
    assert token == "jrv_secret"
    assert captured["trust_env"] is False
    assert captured["timeout"] == 10.0


async def test_forget_then_ensure_pairs_again(tmp_path: Path) -> None:
    hub = _hub(tmp_path)
    hub.token_path.write_text("jrv_old")
    forget_token(hub)
    calls: list[dict[str, object]] = []
    async with _fake_core(hub, calls) as client:
        assert await ensure_token(hub, client=client) == "jrv_secret"
    assert len(calls) == 1
