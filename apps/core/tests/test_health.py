"""Tests for the health endpoint."""

from __future__ import annotations

from fastapi.testclient import TestClient

from jarvis_core import __version__


def test_healthz_returns_ok(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    payload = response.json()
    assert payload == {"status": "ok", "version": __version__}


def test_healthz_response_schema(client: TestClient) -> None:
    response = client.get("/healthz")
    payload = response.json()
    assert set(payload.keys()) == {"status", "version"}
    assert isinstance(payload["status"], str)
    assert isinstance(payload["version"], str)
