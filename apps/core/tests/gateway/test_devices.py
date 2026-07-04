"""Unit tests for the device registry and pairing codes (Phase 4.1)."""

from __future__ import annotations

import json
import stat
from pathlib import Path

from jarvis_core.gateway.devices import DeviceStore, PairingCodes, format_code

# ── DeviceStore ────────────────────────────────────────────────────────


def test_create_and_verify_roundtrip(tmp_path: Path) -> None:
    store = DeviceStore(tmp_path / "devices.json")
    device, token = store.create("iphone", ["mic", "speaker"])
    assert token.startswith("jrv_")
    found = store.verify(token)
    assert found is not None
    assert found.device_id == device.device_id
    assert found.capabilities == ["mic", "speaker"]


def test_verify_rejects_unknown_token(tmp_path: Path) -> None:
    store = DeviceStore(tmp_path / "devices.json")
    store.create("iphone")
    assert store.verify("jrv_not-a-real-token") is None


def test_token_stored_hashed_not_plaintext(tmp_path: Path) -> None:
    path = tmp_path / "devices.json"
    store = DeviceStore(path)
    _, token = store.create("iphone")
    raw = path.read_text(encoding="utf-8")
    assert token not in raw
    assert json.loads(raw)[0]["token_sha256"] != token


def test_store_file_is_owner_only(tmp_path: Path) -> None:
    path = tmp_path / "devices.json"
    DeviceStore(path).create("iphone")
    mode = stat.S_IMODE(path.stat().st_mode)
    assert mode == 0o600


def test_revoke_invalidates_token(tmp_path: Path) -> None:
    store = DeviceStore(tmp_path / "devices.json")
    device, token = store.create("iphone")
    assert store.revoke(device.device_id) is True
    assert store.verify(token) is None
    assert store.revoke(device.device_id) is False


def test_list_devices(tmp_path: Path) -> None:
    store = DeviceStore(tmp_path / "devices.json")
    store.create("iphone")
    store.create("raspberry")
    names = [d.name for d in store.list_devices()]
    assert names == ["iphone", "raspberry"]


def test_verify_sets_last_seen(tmp_path: Path) -> None:
    store = DeviceStore(tmp_path / "devices.json")
    device, token = store.create("iphone")
    assert device.last_seen is None
    found = store.verify(token)
    assert found is not None
    assert found.last_seen is not None


def test_corrupt_store_treated_as_empty(tmp_path: Path) -> None:
    path = tmp_path / "devices.json"
    path.write_text("{not json", encoding="utf-8")
    store = DeviceStore(path)
    assert store.list_devices() == []
    assert store.verify("jrv_whatever") is None


# ── PairingCodes ───────────────────────────────────────────────────────


def test_pairing_code_single_use(tmp_path: Path) -> None:
    codes = PairingCodes(tmp_path / "pairing.json", ttl_seconds=300)
    code, _ = codes.issue()
    assert codes.redeem(code) is True
    assert codes.redeem(code) is False


def test_pairing_code_wrong_code_keeps_pending(tmp_path: Path) -> None:
    codes = PairingCodes(tmp_path / "pairing.json", ttl_seconds=300)
    code, _ = codes.issue()
    assert codes.redeem("WRONGCOD") is False
    assert codes.redeem(code) is True


def test_pairing_code_expires(tmp_path: Path) -> None:
    codes = PairingCodes(tmp_path / "pairing.json", ttl_seconds=-1)
    code, _ = codes.issue()
    assert codes.redeem(code) is False


def test_pairing_code_normalizes_dashes_and_case(tmp_path: Path) -> None:
    codes = PairingCodes(tmp_path / "pairing.json", ttl_seconds=300)
    code, _ = codes.issue()
    assert codes.redeem(format_code(code).lower()) is True


def test_no_pending_code_rejects(tmp_path: Path) -> None:
    codes = PairingCodes(tmp_path / "pairing.json", ttl_seconds=300)
    assert codes.redeem("ABCD2345") is False


def test_issue_replaces_previous_code(tmp_path: Path) -> None:
    codes = PairingCodes(tmp_path / "pairing.json", ttl_seconds=300)
    first, _ = codes.issue()
    second, _ = codes.issue()
    assert first != second
    assert codes.redeem(first) is False
    assert codes.redeem(second) is True


def test_format_code() -> None:
    assert format_code("ABCD2345") == "ABCD-2345"
