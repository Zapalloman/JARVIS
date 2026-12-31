"""Entry point for ``jarvis-terminal`` / ``bin/jarvis-tui``."""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence

from . import pairing
from .app import JarvisTerminal
from .client import CoreClient
from .pairing import PairingError


def main(argv: Sequence[str] | None = None) -> None:
    default_hub = pairing.default_hub()
    parser = argparse.ArgumentParser(
        prog="jarvis-tui", description="Jarvis terminal client (TUI v2)."
    )
    parser.add_argument(
        "--url",
        default=default_hub.base_url,
        help="Jarvis core base URL (default: local Hub).",
    )
    parser.add_argument(
        "--token",
        default=None,
        help="Explicit device token; disables automatic local pairing.",
    )
    args = parser.parse_args(argv)

    hub = pairing.HubPaths(data_dir=default_hub.data_dir, base_url=args.url)
    explicit_token = args.token is not None
    if not explicit_token and not pairing.is_loopback(hub.base_url):
        print(
            "Para un Hub remoto empareja con `jarvis pair` y pasa --token.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    token: str = args.token if explicit_token else ""
    if not explicit_token:
        try:
            token = asyncio.run(pairing.ensure_token(hub))
        except PairingError as exc:
            print(str(exc), file=sys.stderr)
            raise SystemExit(1) from None

    token_holder = [token]

    def factory() -> CoreClient:
        return CoreClient(hub.base_url, token_holder[0])

    async def reauth() -> None:
        pairing.forget_token(hub)
        token_holder[0] = await pairing.pair_locally(hub)

    app = JarvisTerminal(
        factory,
        on_auth_rejected=None if explicit_token else reauth,
    )
    app.run()
