from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

import jarvis_core.cli as cli
from jarvis_core.config import get_settings
from jarvis_core.gateway.devices import PairingCodes


@pytest.fixture
def hub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data = tmp_path / "data"
    monkeypatch.setenv("JARVIS_DATA_DIR", str(data))
    monkeypatch.setenv("JARVIS_PORT", "8765")
    get_settings.cache_clear()
    monkeypatch.setattr(cli, "REPO_ROOT", tmp_path)
    yield data
    get_settings.cache_clear()


def _build_pwa(root: Path) -> None:
    (root / "apps" / "mobile-pwa" / "out").mkdir(parents=True)


def test_app_opens_browser_with_a_live_single_use_code(
    hub: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _build_pwa(tmp_path)
    opened: list[str] = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    result = CliRunner().invoke(cli.app, ["app"])
    assert result.exit_code == 0, result.output
    assert len(opened) == 1
    url = opened[0]
    assert url.startswith("http://127.0.0.1:8765/app/#pair=")
    code = url.split("#pair=", 1)[1]
    codes = PairingCodes(hub / "pairing_code.json")
    assert codes.redeem(code) is True
    assert codes.redeem(code) is False


def test_app_without_browser_prints_the_link(
    hub: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _build_pwa(tmp_path)
    monkeypatch.setattr("webbrowser.open", lambda url: pytest.fail("must not open"))
    result = CliRunner().invoke(cli.app, ["app", "--no-browser"])
    assert result.exit_code == 0
    assert "http://127.0.0.1:8765/app/#pair=" in result.output


def test_app_refuses_when_the_pwa_is_not_built(hub: Path) -> None:
    result = CliRunner().invoke(cli.app, ["app"])
    assert result.exit_code == 1
    assert "npm run build" in result.output
    assert not (hub / "pairing_code.json").exists()


def test_install_creates_a_double_click_launcher(
    hub: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr("webbrowser.open", lambda url: pytest.fail("must not open"))
    result = CliRunner().invoke(cli.app, ["app", "--install"])
    assert result.exit_code == 0, result.output
    launcher = home / "Applications" / "Jarvis.app" / "Contents" / "MacOS" / "Jarvis"
    assert launcher.stat().st_mode & 0o111
    script = launcher.read_text()
    assert script.startswith("#!/bin/sh\n")
    assert script.rstrip().endswith(" app")
    plist = (home / "Applications" / "Jarvis.app" / "Contents" / "Info.plist").read_text()
    assert "<string>Jarvis</string>" in plist
    assert not (hub / "pairing_code.json").exists()
