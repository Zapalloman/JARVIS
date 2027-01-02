from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from jarvis_core.app import PwaStaticFiles


def _client(tmp_path: Path) -> TestClient:
    (tmp_path / "_next" / "static" / "chunks").mkdir(parents=True)
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "sw.js").write_text("// sw")
    (tmp_path / "_next" / "static" / "chunks" / "page-abc.js").write_text("x")
    app = FastAPI()
    app.mount("/app", PwaStaticFiles(directory=tmp_path, html=True), name="pwa")
    return TestClient(app)


def test_html_and_service_worker_are_revalidated(tmp_path: Path) -> None:
    client = _client(tmp_path)
    for url in ("/app/", "/app/sw.js"):
        response = client.get(url)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-cache"


def test_hashed_assets_are_immutable(tmp_path: Path) -> None:
    response = _client(tmp_path).get("/app/_next/static/chunks/page-abc.js")
    assert response.status_code == 200
    assert "immutable" in response.headers["cache-control"]
