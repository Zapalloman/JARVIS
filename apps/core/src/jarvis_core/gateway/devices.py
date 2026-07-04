"""Device registry and pairing codes (Phase 4.1, ADR 0007).

Nodes authenticate to the Hub with a bearer token issued at pairing time.
The plaintext token is returned exactly once (in the pairing response); the
Hub stores only its SHA-256 under ``data_dir/devices.json``. Pairing codes
are short-lived, single-use, and persisted hashed to a small file so the CLI
(``jarvis pair``) and the server process can share them without RPC.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

log = logging.getLogger(__name__)

# No I/L/O/0/1 — pairing codes get read aloud / typed on a phone.
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 8

# Refresh last_seen at most this often to avoid a disk write per request.
_LAST_SEEN_GRANULARITY_S = 60.0


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _write_private(path: Path, payload: str) -> None:
    """Write atomically with owner-only permissions (tokens live here)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(payload, encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(path)


class Device(BaseModel):
    """One paired node (phone, Raspberry, USB-extender…)."""

    device_id: str
    name: str
    token_sha256: str
    capabilities: list[str] = Field(default_factory=list)
    created_at: str
    last_seen: str | None = None


class DeviceStore:
    """Paired-device registry backed by a JSON file under ``data_dir``."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _load(self) -> list[Device]:
        if not self._path.exists():
            return []
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            return [Device.model_validate(item) for item in raw]
        except (json.JSONDecodeError, ValueError):
            log.exception("device store %s is corrupt — treating as empty", self._path)
            return []

    def _save(self, devices: list[Device]) -> None:
        payload = json.dumps([d.model_dump() for d in devices], indent=2)
        _write_private(self._path, payload)

    def create(self, name: str, capabilities: list[str] | None = None) -> tuple[Device, str]:
        """Register a device; returns (device, plaintext token) — token shown once."""
        token = "jrv_" + secrets.token_urlsafe(32)
        device = Device(
            device_id=secrets.token_hex(6),
            name=name,
            token_sha256=_sha256(token),
            capabilities=capabilities or [],
            created_at=_utcnow(),
        )
        devices = self._load()
        devices.append(device)
        self._save(devices)
        log.info("device paired: %s (%s)", device.name, device.device_id)
        return device, token

    def verify(self, token: str) -> Device | None:
        """Return the device holding this token, refreshing its last_seen."""
        digest = _sha256(token)
        devices = self._load()
        for device in devices:
            if hmac.compare_digest(device.token_sha256, digest):
                self._touch(device, devices)
                return device
        return None

    def _touch(self, device: Device, devices: list[Device]) -> None:
        now = datetime.now(UTC)
        if device.last_seen is not None:
            try:
                elapsed = (now - datetime.fromisoformat(device.last_seen)).total_seconds()
                if elapsed < _LAST_SEEN_GRANULARITY_S:
                    return
            except ValueError:
                pass
        device.last_seen = _utcnow()
        self._save(devices)

    def list_devices(self) -> list[Device]:
        return self._load()

    def revoke(self, device_id: str) -> bool:
        """Remove a device; its token stops verifying immediately."""
        devices = self._load()
        remaining = [d for d in devices if d.device_id != device_id]
        if len(remaining) == len(devices):
            return False
        self._save(remaining)
        log.info("device revoked: %s", device_id)
        return True


class PairingCodes:
    """Short-lived, single-use pairing codes shared via a file on the Hub.

    ``jarvis pair`` (CLI process) issues a code and writes its hash + expiry;
    the server process redeems it on ``POST /v1/pair`` and deletes the file.
    Only one code can be pending at a time — issuing replaces any previous one.
    """

    def __init__(self, path: Path, ttl_seconds: float = 300.0) -> None:
        self._path = path
        self._ttl = ttl_seconds

    def issue(self) -> tuple[str, float]:
        """Create a new code; returns (code, expires_at epoch seconds)."""
        code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))
        expires_at = time.time() + self._ttl
        payload = json.dumps({"code_sha256": _sha256(code), "expires_at": expires_at})
        _write_private(self._path, payload)
        return code, expires_at

    def redeem(self, code: str) -> bool:
        """Consume the pending code. True exactly once per issued, live code."""
        if not self._path.exists():
            return False
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            expected = str(data["code_sha256"])
            expires_at = float(data["expires_at"])
        except (json.JSONDecodeError, KeyError, ValueError, TypeError):
            log.exception("pairing-code file %s is corrupt — discarding", self._path)
            self._path.unlink(missing_ok=True)
            return False
        if time.time() > expires_at:
            self._path.unlink(missing_ok=True)
            return False
        normalized = code.strip().replace("-", "").upper()
        if not hmac.compare_digest(expected, _sha256(normalized)):
            return False
        self._path.unlink(missing_ok=True)
        return True


def format_code(code: str) -> str:
    """XXXX-XXXX display form for an 8-char pairing code."""
    return f"{code[:4]}-{code[4:]}" if len(code) == 8 else code
