"""The mobile PWA shell (Phase 4.2) is served at /app when built."""

from __future__ import annotations

from fastapi.testclient import TestClient

from jarvis_core.config import REPO_ROOT

_PWA_BUILT = (REPO_ROOT / "apps" / "mobile-pwa" / "out").is_dir()


def test_pwa_shell_at_app(anon_client: TestClient) -> None:
    """Served without a device token (it IS the pairing screen) when built;
    a checkout without the npm build simply has no /app route."""
    resp = anon_client.get("/app/")
    if _PWA_BUILT:
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]
    else:
        assert resp.status_code == 404


def test_api_still_guarded_next_to_pwa(anon_client: TestClient) -> None:
    resp = anon_client.post("/v1/tts/synthesize", json={"text": "hola"})
    assert resp.status_code == 401


def test_pwa_manifest(anon_client: TestClient) -> None:
    """Slice 3: the shell ships a web app manifest scoped to /app/."""
    resp = anon_client.get("/app/manifest.json")
    if _PWA_BUILT:
        assert resp.status_code == 200
        data = resp.json()
        assert data["start_url"] == "/app/"
        assert data["scope"] == "/app/"
        assert data["display"] == "standalone"
        assert any(icon["purpose"] == "maskable" for icon in data["icons"] if "purpose" in icon)
    else:
        assert resp.status_code == 404


def test_pwa_service_worker(anon_client: TestClient) -> None:
    """Slice 3: sw.js is served from inside the /app/ scope."""
    resp = anon_client.get("/app/sw.js")
    if _PWA_BUILT:
        assert resp.status_code == 200
        assert "javascript" in resp.headers["content-type"]
        assert 'startsWith("/app")' in resp.text  # only ever intercepts /app/*
    else:
        assert resp.status_code == 404


def test_pwa_icons(anon_client: TestClient) -> None:
    """Slice 3: home-screen icons exist (iOS apple-touch + manifest PNGs)."""
    for path in ("/app/apple-touch-icon.png", "/app/icon-192.png", "/app/icon-512.png"):
        resp = anon_client.get(path)
        if _PWA_BUILT:
            assert resp.status_code == 200
            assert resp.headers["content-type"] == "image/png"
        else:
            assert resp.status_code == 404
