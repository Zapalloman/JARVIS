"""UI-only pilot tests must never boot providers, memory or ML prewarm."""

import pytest


@pytest.fixture(autouse=True)
def isolate_ui_pilots(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.module.__name__.split(".")[-1] in {"test_app_smoke", "test_confirm_gate"}:
        from jarvis_tui.app import JarvisApp

        monkeypatch.setattr(JarvisApp, "_init_orchestrator", lambda self: None)
