"""Tests for Settings helpers (config.py)."""

from __future__ import annotations

import pytest

from jarvis_core.config import Settings


def _settings(app_commands: str = "") -> Settings:
    return Settings(_env_file=None, JARVIS_APP_COMMANDS=app_commands)  # type: ignore[call-arg]


def test_app_commands_empty_by_default() -> None:
    assert _settings().parsed_app_commands() == {}


def test_app_commands_valid_json() -> None:
    settings = _settings('{"terminal": ["kitty"], "files": ["thunar"]}')
    assert settings.parsed_app_commands() == {
        "terminal": ["kitty"],
        "files": ["thunar"],
    }


def test_app_commands_alias_normalized() -> None:
    settings = _settings('{" Terminal ": ["kitty"]}')
    assert settings.parsed_app_commands() == {"terminal": ["kitty"]}


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        '["kitty"]',  # not an object
        "42",
    ],
)
def test_app_commands_malformed_degrades_to_empty(raw: str) -> None:
    assert _settings(raw).parsed_app_commands() == {}


def test_app_commands_bad_entries_skipped() -> None:
    settings = _settings('{"terminal": ["kitty"], "bad1": "kitty", "bad2": [], "bad3": [1, 2]}')
    assert settings.parsed_app_commands() == {"terminal": ["kitty"]}
