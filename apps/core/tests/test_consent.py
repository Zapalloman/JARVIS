"""Tests for the persisted cloud-routing consent (ADR 0004)."""

from __future__ import annotations

from pathlib import Path

from jarvis_core.consent import (
    grant_personal_cloud_consent,
    grant_tool_consent,
    is_personal_cloud_consented,
    is_tool_consented,
)


def test_absent_file_means_no_consent(tmp_path: Path) -> None:
    assert is_personal_cloud_consented(tmp_path / "consent.json") is False


def test_grant_then_read_roundtrips(tmp_path: Path) -> None:
    path = tmp_path / "consent.json"
    grant_personal_cloud_consent(path)
    assert is_personal_cloud_consented(path) is True


def test_grant_creates_parent_dirs(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "dir" / "consent.json"
    grant_personal_cloud_consent(path)
    assert path.exists()
    assert is_personal_cloud_consented(path) is True


def test_corrupt_file_reads_as_no_consent(tmp_path: Path) -> None:
    path = tmp_path / "consent.json"
    path.write_text("{not json", encoding="utf-8")
    assert is_personal_cloud_consented(path) is False


def test_grant_is_idempotent_and_preserves_other_keys(tmp_path: Path) -> None:
    path = tmp_path / "consent.json"
    path.write_text('{"other": 1}', encoding="utf-8")
    grant_personal_cloud_consent(path)
    grant_personal_cloud_consent(path)
    assert is_personal_cloud_consented(path) is True
    import json

    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["other"] == 1


def test_tool_consent_roundtrip_and_isolation(tmp_path: Path) -> None:
    path = tmp_path / "consent.json"
    assert is_tool_consented(path, "gmail_send") is False
    grant_tool_consent(path, "gmail_send")
    assert is_tool_consented(path, "gmail_send") is True
    # Granting one tool does not consent others.
    assert is_tool_consented(path, "calendar_create_event") is False


def test_tool_consent_idempotent_and_coexists_with_cloud(tmp_path: Path) -> None:
    path = tmp_path / "consent.json"
    grant_personal_cloud_consent(path)
    grant_tool_consent(path, "gmail_send")
    grant_tool_consent(path, "gmail_send")  # idempotent — no duplicate
    grant_tool_consent(path, "gmail_draft")
    assert is_personal_cloud_consented(path) is True
    assert is_tool_consented(path, "gmail_send") is True
    assert is_tool_consented(path, "gmail_draft") is True
    import json

    assert json.loads(path.read_text(encoding="utf-8"))["tools"].count("gmail_send") == 1
