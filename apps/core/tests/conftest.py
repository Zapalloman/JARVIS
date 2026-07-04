"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jarvis_core.app import create_app
from jarvis_core.config import get_settings


@pytest.fixture
def gateway_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Isolated data_dir + no orchestrator build, with the settings cache reset."""
    data_dir = tmp_path / "data"
    monkeypatch.setenv("JARVIS_DATA_DIR", str(data_dir))
    monkeypatch.setenv("JARVIS_GATEWAY_ORCHESTRATOR", "0")
    get_settings.cache_clear()
    yield data_dir
    get_settings.cache_clear()


@pytest.fixture
def client(gateway_env: Path) -> Iterator[TestClient]:
    """App client authenticated as a paired device (Phase 4.1 gateway auth)."""
    app = create_app()
    with TestClient(app) as c:
        _, token = app.state.device_store.create("test-client")
        c.headers.update({"Authorization": f"Bearer {token}"})
        yield c


@pytest.fixture
def anon_client(gateway_env: Path) -> Iterator[TestClient]:
    """App client with no device token (for auth-rejection tests)."""
    app = create_app()
    with TestClient(app) as c:
        yield c
