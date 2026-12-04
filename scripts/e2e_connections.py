#!/usr/bin/env python3
"""End-to-end check of Conexiones against synthetic sites and the real BrowserOS.

A local HTTP server plays several fake services, each with its own session
flag. The harness flips those flags itself to stand in for the owner signing
in or a session expiring: no password is typed, no cookie is stored and no
real account is touched. Every check goes through the production code in
``jarvis_core.connections.browser`` (tab opening, snapshots, classification).

Sites:
- ``/r``  redirect style (generic "custom" service): signed out → 302 to /r/login.
- ``/c``  Canvas-like (catalog "canvas" with a base URL): {base}/ and {base}/login.
- ``/q``  same-URL style (like WhatsApp's QR screen): only the page text changes.
- ``/x``  a sign-in that lands on another host: must never count as signed in.

Usage: uv run --project apps/core python scripts/e2e_connections.py [--json out.json]
Exit code 0 only when every step matches its expectation.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from jarvis_core.connections import browser as conn_browser
from jarvis_core.connections import catalog, service
from jarvis_core.connections.catalog import ServiceTemplate
from jarvis_core.connections.store import Connection, ConnectionStore
from jarvis_core.tools.builtins.browser.actor import BrowserActor

SIGNED_IN: dict[str, bool] = {"r": False, "c": False, "q": False, "x": False}
PORT = 0

FILLER = " ".join(f"Elemento de prueba número {i}." for i in range(20))

# Login pages poll this state and move on by themselves once the flag is set,
# like a real site redirecting after the owner submits the form.
POLL_JS = """<script>
setInterval(async () => {{
  const r = await fetch('/__state/{site}');
  if ((await r.text()) === '1') location.href = '{target}';
}}, 700);
</script>"""

RELOAD_JS = """<script>
setInterval(async () => {{
  const r = await fetch('/__state/{site}');
  if ((await r.text()) === '{want}') location.reload();
}}, 700);
</script>"""


def _page(title: str, body: str) -> bytes:
    return (
        f"<!doctype html><html lang=es><head><meta charset=utf-8><title>{title}</title>"
        f"</head><body><h1>{title}</h1>{body}</body></html>"
    ).encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:  # quiet
        pass

    def _send(self, body: bytes, status: int = 200, location: str = "") -> None:
        self.send_response(status)
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = self.path.split("?")[0]
        if path.startswith("/__state/"):
            site = path.rsplit("/", 1)[-1]
            self._send(b"1" if SIGNED_IN.get(site) else b"0")
            return
        site = path.strip("/").split("/")[0]
        rest = path[len(site) + 1 :].strip("/")
        if site in ("r", "c"):
            if rest == "login":
                if SIGNED_IN[site]:
                    self._send(b"", 302, f"/{site}/")
                    return
                form = (
                    "<form><label>Usuario <input name=u></label>"
                    "<label>Clave <input type=password name=p></label>"
                    "<button>Ingresar</button></form>"
                )
                self._send(
                    _page("Iniciar sesión", form + POLL_JS.format(site=site, target=f"/{site}/"))
                )
                return
            if not SIGNED_IN[site]:
                self._send(b"", 302, f"/{site}/login")
                return
            self._send(_page("Panel", f"<p>Hola, usuario de prueba.</p><p>{FILLER}</p>"))
            return
        if site == "q":
            if SIGNED_IN["q"]:
                body = f'<input aria-label="Buscar un chat"><p>{FILLER}</p>' + RELOAD_JS.format(
                    site="q", want="0"
                )
                self._send(_page("Chats", body))
            else:
                body = (
                    f"<p>Escanea el código QR con tu teléfono.</p><p>{FILLER}</p>"
                    + RELOAD_JS.format(site="q", want="1")
                )
                self._send(_page("Vincular dispositivo", body))
            return
        if site == "x":
            if rest == "login":
                target = f"http://localhost:{PORT}/x/home"
                self._send(_page("Acceso", POLL_JS.format(site="x", target=target)))
                return
            if rest == "home":
                self._send(_page("Otro sitio", f"<p>{FILLER}</p>"))
                return
            self._send(b"", 302, "/x/login")
            return
        self._send(_page("No encontrado", ""), 404)


@dataclass
class Step:
    name: str
    expected: str
    got: str = ""
    seconds: float = 0.0

    @property
    def ok(self) -> bool:
        return self.got == self.expected


async def _flip_later(site: str, value: bool, delay: float) -> None:
    await asyncio.sleep(delay)
    SIGNED_IN[site] = value


async def run() -> list[Step]:
    base = f"http://127.0.0.1:{PORT}"
    # A same-URL service like WhatsApp, pointed at the synthetic site.
    qr = ServiceTemplate(
        "e2e_qr",
        "QR de prueba",
        "Pruebas",
        "{base}/",
        "{base}/",
        signed_out_text=r"Escanea el código",
        needs_base_url=True,
    )
    catalog._BY_ID[qr.id] = qr

    redirect = Connection("r", "custom", "Sitio redirección", f"{base}/r")
    canvas = Connection("c", "canvas", "Canvas de prueba", f"{base}/c")
    same_url = Connection("q", qr.id, "QR de prueba", f"{base}/q")
    other_host = Connection("x", "custom", "Otro host", f"{base}/x")

    steps: list[Step] = []

    async def step(name: str, expected: str, coro: Any) -> None:
        t0 = time.monotonic()
        try:
            got = await coro
        except Exception as exc:  # recorded as a failure, the run goes on
            got = f"error: {type(exc).__name__}: {exc}"
        steps.append(Step(name, expected, str(got), round(time.monotonic() - t0, 1)))
        mark = "OK " if steps[-1].ok else "FAIL"
        print(f"[{mark}] {name}: expected {expected}, got {got} ({steps[-1].seconds}s)", flush=True)

    for conn, site in ((redirect, "r"), (canvas, "c"), (same_url, "q")):
        SIGNED_IN[site] = False
        await step(f"{site}: check without a session", "signed_out", conn_browser.check(conn))
        flip = asyncio.create_task(_flip_later(site, True, 5.0))
        await step(
            f"{site}: guided sign-in (owner signs in after 5 s)",
            "signed_in",
            conn_browser.guide_sign_in(conn, wait_seconds=40),
        )
        await flip
        await step(f"{site}: check with a session", "signed_in", conn_browser.check(conn))
        SIGNED_IN[site] = False
        await step(
            f"{site}: check after the session expired", "signed_out", conn_browser.check(conn)
        )

    SIGNED_IN["r"] = False
    await step(
        "r: guided sign-in the owner abandons (times out)",
        "signed_out",
        conn_browser.guide_sign_in(redirect, wait_seconds=10),
    )

    SIGNED_IN["x"] = False
    flip = asyncio.create_task(_flip_later("x", True, 4.0))
    await step(
        "x: sign-in that ends on another host is not trusted",
        "unknown",
        conn_browser.guide_sign_in(other_host, wait_seconds=15),
    )
    await flip

    # Phase 2: a browser task that lands on the sign-in page names the service.
    async def task_reply(url: str, listed: bool) -> str:
        with tempfile.TemporaryDirectory(prefix="jarvis-e2e-conn-") as temp:
            store = ConnectionStore(Path(temp) / "connections.json")
            if listed:
                store.add("custom", "Portal de prueba", url)
            service.default_store = lambda: store
            actor = BrowserActor()
            actor.begin("Revisa el portal y dime qué hay pendiente")
            page = await conn_browser._open_tab(url, background=True)
            try:
                await asyncio.sleep(conn_browser.SETTLE_SECONDS)
                observed, snapshot = await conn_browser._observe(page)
                actor.observe({"snapshot": snapshot}, observed)
            finally:
                await conn_browser._close_tab(page)
            reply = actor.finish("No hay nada pendiente.")
            marked = store.load()[0].status if listed else "-"
            if listed and "reconecta Portal de prueba" in reply and marked == "signed_out":
                return "reconnect offered"
            if not listed and "Otro sitio" in reply:
                return "custom offered"
            return f"reply={reply!r} status={marked}"

    SIGNED_IN["r"] = False
    await step(
        "task on a listed service's sign-in page offers to reconnect",
        "reconnect offered",
        task_reply(f"{base}/r", listed=True),
    )
    await step(
        "task on an unknown site's sign-in page offers to add it",
        "custom offered",
        task_reply(f"{base}/r", listed=False),
    )
    return steps


def main() -> int:
    global PORT
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, help="write the results here")
    args = parser.parse_args()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    PORT = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    conn_browser.SETTLE_SECONDS = 2.5
    conn_browser.POLL_SECONDS = 1.5
    try:
        steps = asyncio.run(run())
    finally:
        server.shutdown()
    passed = sum(s.ok for s in steps)
    print(f"\n{passed}/{len(steps)} steps passed")
    if args.json:
        args.json.write_text(
            json.dumps(
                {
                    "passed": passed,
                    "total": len(steps),
                    "steps": [{**s.__dict__, "ok": s.ok} for s in steps],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    return 0 if passed == len(steps) else 1


if __name__ == "__main__":
    sys.exit(main())
