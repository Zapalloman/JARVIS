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
