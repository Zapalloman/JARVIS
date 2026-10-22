"""PWA "Conexiones" endpoints: paired devices only, synthetic browser."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from jarvis_core.connections import browser as conn_browser
from jarvis_core.connections.store import Connection


def test_connections_require_a_paired_device(anon_client: TestClient) -> None:
    assert anon_client.get("/v1/connections").status_code == 401
    assert anon_client.post("/v1/connections", json={"service": "gmail"}).status_code == 401


def test_catalog_and_empty_list(client: TestClient) -> None:
    body = client.get("/v1/connections").json()
    assert body["connections"] == []
    ids = {t["id"] for t in body["catalog"]}
    assert {"gmail", "canvas", "whatsapp", "custom"} <= ids
    canvas = next(t for t in body["catalog"] if t["id"] == "canvas")
    assert canvas["needs_base_url"] is True
    assert canvas["host"] == ""


def test_add_list_and_remove(client: TestClient) -> None:
    added = client.post(
        "/v1/connections", json={"service": "canvas", "label": "Canvas U", "base_url": "u.example"}
    )
    assert added.status_code == 201
    assert added.json() == {
        "id": "canvas-u",
        "service": "canvas",
        "label": "Canvas U",
        "host": "u.example",
        "status": "never",
        "checked_at": "",
    }
    assert [c["id"] for c in client.get("/v1/connections").json()["connections"]] == ["canvas-u"]
    assert client.delete("/v1/connections/canvas-u").status_code == 204
    assert client.delete("/v1/connections/canvas-u").status_code == 404


@pytest.mark.parametrize(
    "payload",
    [{"service": "nope"}, {"service": "moodle"}, {"service": "x" * 41}],
)
def test_add_rejects_bad_input(client: TestClient, payload: dict[str, Any]) -> None:
    assert client.post("/v1/connections", json=payload).status_code == 422


def test_check_updates_status(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_check(connection: Connection) -> str:
        return "signed_out"

    monkeypatch.setattr(conn_browser, "check", fake_check)
    client.post("/v1/connections", json={"service": "gmail"})
    resp = client.post("/v1/connections/gmail/check")
    assert resp.status_code == 200
    assert resp.json()["status"] == "signed_out"
    assert resp.json()["checked_at"]
    assert client.post("/v1/connections/none/check").status_code == 404


def test_sign_in_reports_waiting_then_result(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_guide(connection: Connection, **_: Any) -> str:
        await asyncio.sleep(0.2)
        return "signed_in"

    monkeypatch.setattr(conn_browser, "guide_sign_in", fake_guide)
    client.post("/v1/connections", json={"service": "gmail", "label": "Gmail trabajo"})
    started = client.post("/v1/connections/gmail-trabajo/sign-in")
    assert started.status_code == 202
    assert started.json()["status"] == "waiting"
    assert client.get("/v1/connections").json()["connections"][0]["status"] == "waiting"
    deadline = time.monotonic() + 3
    status = "waiting"
    while status == "waiting" and time.monotonic() < deadline:
        time.sleep(0.05)
        status = client.get("/v1/connections").json()["connections"][0]["status"]
    assert status == "signed_in"
