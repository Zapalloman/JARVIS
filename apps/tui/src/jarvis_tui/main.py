"""Entry point for the `jarvis-tui` script."""

from __future__ import annotations

import typer

from jarvis_tui.app import JarvisApp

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
