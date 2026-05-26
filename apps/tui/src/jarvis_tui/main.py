"""Entry point for the `jarvis-tui` script."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import typer

from jarvis_tui.app import JarvisApp


def _configure_logging() -> Path:
    """Route logs to a file so tool-loop diagnostics survive the TUI.

    Textual captures stdout/stderr; without a FileHandler the orchestrator's
    `_log.info("tool-loop round ...")` lines are dropped silently. The path
    can be overridden with JARVIS_TUI_LOG_FILE. The level honours
    JARVIS_LOG_LEVEL (default INFO) so `JARVIS_LOG_LEVEL=DEBUG` actually
    surfaces tool-execution errors (e.g. the `_execute_tool_call` "tool raised"
    line) instead of being silently forced to INFO.
    """
    path = Path(os.environ.get("JARVIS_TUI_LOG_FILE", "/tmp/jarvis-tui.log"))
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, mode="a", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-5s %(name)s | %(message)s"))
    root = logging.getLogger()
    level_name = os.environ.get("JARVIS_LOG_LEVEL", "INFO").upper()
    root.setLevel(getattr(logging, level_name, logging.INFO))
    # Avoid duplicate handlers if main() is somehow re-entered.
    if not any(isinstance(h, logging.FileHandler) for h in root.handlers):
        root.addHandler(handler)
    return path


tui_app = typer.Typer(add_completion=False)


@tui_app.command()
def run(
    config_providers: str | None = typer.Option(
        None, "--config-providers", help="Ruta a providers.yaml."
    ),
    config_router: str | None = typer.Option(None, "--config-router", help="Ruta a router.yaml."),
    timezone: str | None = typer.Option(
        None, "--timezone", "-z", help="IANA timezone (ej. America/Santiago)."
    ),
) -> None:
    """Abre la interfaz TUI de Jarvis."""
    log_path = _configure_logging()
    logging.getLogger("jarvis_tui").info("jarvis-tui starting; logs → %s", log_path)
    app = JarvisApp(
        config_providers=config_providers,
        config_router=config_router,
        timezone=timezone,
    )
    app.run()


def main() -> None:
    tui_app()


if __name__ == "__main__":
    main()
