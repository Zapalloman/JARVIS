"""Zero-touch pairing for a terminal running on the Hub itself.

The terminal authenticates like any other node: a bearer token from
``POST /v1/pair``. Pairing normally needs a code from ``jarvis pair`` typed
on the device. Here the terminal runs on the Hub, as the same OS user that
owns ``data_dir``, so it issues that code itself through the same
``PairingCodes`` file and redeems it at once over loopback. That grants
nothing new: whoever can write ``data_dir`` could already run ``jarvis pair``.

Rules:
- Only for a loopback core URL; a remote Hub still needs a manual pairing.
- The token is saved owner-only (0600) under ``data_dir`` and never printed.
- A token the core rejects is thrown away and replaced once, not retried.
"""

from __future__ import annotations

import os
import socket
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx

TOKEN_FILE = "terminal_token"
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class PairingError(RuntimeError):
    """The terminal could not get a token (core down, remote URL, refused)."""


@dataclass(frozen=True)
class HubPaths:
    data_dir: Path
    base_url: str  # e.g. http://127.0.0.1:8765

    @property
    def token_path(self) -> Path:
        return self.data_dir / TOKEN_FILE


def default_hub() -> HubPaths:
    """Hub location from the core's own settings (~/JARVIS/.env)."""
    from jarvis_core.config import get_settings

    s = get_settings()
    host = "127.0.0.1" if s.host in ("0.0.0.0", "::", "") else s.host
    return HubPaths(data_dir=s.data_dir, base_url=f"http://{host}:{s.port}")


def is_loopback(base_url: str) -> bool:
    return (urlsplit(base_url).hostname or "") in _LOOPBACK


def load_token(hub: HubPaths) -> str | None:
    try:
        token = hub.token_path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    return token or None


def _save_token(hub: HubPaths, token: str) -> None:
    hub.data_dir.mkdir(parents=True, exist_ok=True)
    tmp = hub.token_path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(token)
    os.chmod(tmp, 0o600)
    os.replace(tmp, hub.token_path)


def forget_token(hub: HubPaths) -> None:
    hub.token_path.unlink(missing_ok=True)


async def pair_locally(hub: HubPaths, *, client: httpx.AsyncClient | None = None) -> str:
    """Issue a pairing code on disk, redeem it over loopback, save the token."""
    if not is_loopback(hub.base_url):
        raise PairingError(
            "Automatic pairing only works with a Hub on this machine. "
            "Run `jarvis pair` on the Hub and pass --token."
        )
    from jarvis_core.config import get_settings
    from jarvis_core.gateway.devices import PairingCodes

    codes = PairingCodes(
        hub.data_dir / "pairing_code.json",
        ttl_seconds=min(60.0, get_settings().pairing_ttl_seconds),
    )
    code, _ = codes.issue()
    name = f"terminal ({socket.gethostname()})"[:64]
    body = {"code": code, "name": name, "capabilities": []}
    own = client is None
    http = client or httpx.AsyncClient(timeout=10.0, trust_env=False)
    try:
        resp = await http.post(f"{hub.base_url}/v1/pair", json=body)
    except httpx.HTTPError as exc:
        raise PairingError(f"Jarvis core is not reachable at {hub.base_url}.") from exc
    finally:
        if own:
            await http.aclose()
    if resp.status_code != 201:
        raise PairingError(f"The core refused pairing (HTTP {resp.status_code}).")
    token = str(resp.json()["token"])
    _save_token(hub, token)
    return token


async def ensure_token(hub: HubPaths, *, client: httpx.AsyncClient | None = None) -> str:
    """Saved token if any, else pair locally."""
    return load_token(hub) or await pair_locally(hub, client=client)
