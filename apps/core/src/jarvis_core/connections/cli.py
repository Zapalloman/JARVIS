"""`jarvis setup` and `jarvis conexiones`: pick services, sign in, check sessions."""

from __future__ import annotations

import asyncio
from collections import defaultdict

import typer

from jarvis_core.connections.browser import check, guide_sign_in
from jarvis_core.connections.catalog import CATALOG, CUSTOM, ServiceTemplate
from jarvis_core.connections.store import Connection, ConnectionStore, Status

ICONS: dict[Status, str] = {
    "signed_in": "✅ conectado",
    "signed_out": "⚠️  sesión cerrada o vencida",
    "unknown": "❔ no se pudo comprobar",
    "never": "·  sin comprobar",
}


def print_connections(connections: list[Connection]) -> None:
    if not connections:
        typer.echo("Aún no tienes conexiones. Ejecuta `jarvis setup` para agregarlas.")
        return
    for c in connections:
        typer.echo(f"  {c.label:<28} {ICONS[c.status]}")


def numbered_catalog() -> list[ServiceTemplate]:
    """Catalog grouped by category, numbered in display order, plus 'Otro sitio'."""
    groups: dict[str, list[ServiceTemplate]] = defaultdict(list)
    for template in CATALOG:
        groups[template.category].append(template)
    ordered = [t for category in groups for t in groups[category]] + [CUSTOM]
    n = 0
    for category, templates in [*groups.items(), ("Otros", [CUSTOM])]:
        typer.echo(f"\n  {category}")
        for template in templates:
            n += 1
            typer.echo(f"   {n:>2}. {template.name}")
    return ordered


def parse_choice(raw: str, size: int) -> list[int]:
    """'1, 3,5-7' → [0, 2, 4, 5, 6]; ignores anything out of range."""
    picked: list[int] = []
    for part in raw.replace(" ", "").split(","):
        if not part:
            continue
        lo, _, hi = part.partition("-")
        if not lo.isdigit() or (hi and not hi.isdigit()):
            continue
        for n in range(int(lo), int(hi or lo) + 1):
            if 1 <= n <= size and n - 1 not in picked:
                picked.append(n - 1)
    return picked


async def _sign_in(store: ConnectionStore, connections: list[Connection]) -> None:
    for c in connections:
        answer = typer.prompt(
            f"\n{c.label}: [Enter] abrir para iniciar sesión · s saltar",
            default="",
            show_default=False,
        )
        if answer.strip().lower().startswith("s"):
            continue
        typer.echo(
            "  Inicia sesión en la ventana de BrowserOS. Jarvis no ve ni guarda tu contraseña."
        )
        typer.echo("  Esperando hasta 5 minutos (cierra la pestaña para saltarlo)…")
        status = await guide_sign_in(c)
        store.update_status(c.id, status)
        typer.echo(f"  {ICONS[status]}")


async def run_setup(store: ConnectionStore) -> None:
    typer.echo("Conexiones de Jarvis: los servicios que usará en tu nombre.\n")
    current = store.load()
    if current:
        typer.echo("Ya tienes:")
        print_connections(current)
    ordered = numbered_catalog()
    raw = typer.prompt(
        "\nElige los que usarás (ej. 1,3,5-7; Enter para no agregar)",
        default="",
        show_default=False,
    )
    added: list[Connection] = []
    for index in parse_choice(raw, len(ordered)):
        template = ordered[index]
        base = ""
        if template.needs_base_url:
            base = typer.prompt(
                f"{template.name}: dirección de tu sitio (ej. tu-u.instructure.com)"
            )
        label = typer.prompt(
            f"{template.name}: nombre para esta cuenta (ej. '{template.name} trabajo')",
            default=template.name,
        )
        try:
            added.append(store.add(template.id, label, base))
        except ValueError as exc:
            typer.echo(f"  ✗ {exc}")
    pending = [c for c in store.load() if c.status != "signed_in"]
    if pending and typer.confirm(
        f"\n¿Iniciar sesión ahora en {len(pending)} servicio(s)?", default=True
    ):
        await _sign_in(store, pending)
    typer.echo("\nListo. Revisa el estado cuando quieras con `jarvis conexiones`.")


async def run_status(store: ConnectionStore, *, login: bool) -> None:
    connections = store.load()
    if not connections:
        print_connections(connections)
        return
    typer.echo("Comprobando sesiones…")
    for c in connections:
        try:
            status = await check(c)
        except Exception as exc:  # BrowserOS down, tab error: report, keep going
            typer.echo(f"  {c.label}: no se pudo comprobar ({type(exc).__name__})")
            status = "unknown"
        store.update_status(c.id, status)
    connections = store.load()
    print_connections(connections)
    expired = [c for c in connections if c.status == "signed_out"]
    if expired and (
        login or typer.confirm(f"\n¿Reabrir {len(expired)} para iniciar sesión?", default=True)
    ):
        await _sign_in(store, expired)


def run(coro_factory: object) -> None:
    from jarvis_core.tools.builtins.browser import session

    async def _main() -> None:
        try:
            await coro_factory()  # type: ignore[operator]
        finally:
            await session.close_session()

    asyncio.run(_main())
