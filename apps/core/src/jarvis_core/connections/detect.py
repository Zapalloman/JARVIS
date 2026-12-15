"""Recognise when a browser task lands on a sign-in screen, and say what to do.

A task that hits a sign-in page cannot go on: Jarvis never types passwords.
Instead of a generic failure it names the service and offers the owner's next
step: reconnect a service already in the owner's list (which is also marked
as signed out, so the Conexiones screen shows it), or add a known one.

Shared identity providers (accounts.google.com, Microsoft) serve the sign-in
for several services, so the service is told apart by the host of the page
the task came from or by the URL the provider returns to (``continue=``).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlparse

from jarvis_core.connections.catalog import (
    CATALOG,
    GENERIC_SIGNED_OUT_URL,
    ServiceTemplate,
    get_template,
)
from jarvis_core.connections.store import Connection, ConnectionStore

log = logging.getLogger(__name__)

SIGN_IN_WORDS = re.compile(
    r"contrase[nñ]a|password|iniciar sesi[oó]n|inicia sesi[oó]n|ingresar|acceder|"
    r"sign in|log in|login",
    re.IGNORECASE,
)

IDENTITY_HOSTS = ("accounts.google.com", "login.microsoftonline.com", "login.live.com")


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _return_hosts(url: str) -> set[str]:
    """Hosts named in the query of a sign-in URL (``continue=``, ``redirect_uri=``…)."""
    hosts: set[str] = set()
    for _, value in parse_qsl(urlparse(url).query):
        value = unquote(value)
        if re.match(r"https?://", value):
            hosts.add(_host(value))
    return hosts


@dataclass(frozen=True)
class SignInWall:
    name: str
    connection_id: str = ""  # set when the service is in the owner's list
    service: str = ""  # catalog id when known
    host: str = ""

    def message(self) -> str:
        if self.connection_id:
            return (
                f"Tu sesión de {self.name} está cerrada: llegué a su pantalla de inicio de "
                f"sesión y no escribo contraseñas. Di «reconecta {self.name}» y te abro la "
                "página para que entres, o usa Conexiones."
            )
        if self.service:
            return (
                f"{self.name} pide iniciar sesión y aún no está en tus conexiones. "
                f"Di «conecta {self.name}» y te abro la página para que entres; "
                "yo no escribo contraseñas."
            )
        return (
            f"La página {self.host} pide iniciar sesión y no escribo contraseñas. "
            "Puedes agregarla en Conexiones como «Otro sitio» para entrar una vez y que "
            "la sesión quede guardada."
        )


def _matches(
    template: ServiceTemplate, home: str, url: str, text: str, hint_hosts: set[str]
) -> bool:
    if not template.is_signed_out(url, text):
        return False
    home_host, host = _host(home), _host(url)
    if host == home_host:
        return True
    if host in IDENTITY_HOSTS:
        return home_host in hint_hosts
    return False


def find_wall(
    url: str,
    text: str = "",
    *,
    previous_url: str = "",
    store: ConnectionStore | None = None,
) -> SignInWall | None:
    """The sign-in wall this page is, or None when it is not a sign-in screen."""
    if not url or not re.match(r"https?://", url):
        return None
    any_signed_out = re.search(GENERIC_SIGNED_OUT_URL, url, re.IGNORECASE) or any(
        t.is_signed_out(url, text) for t in CATALOG if not t.needs_base_url
    )
    connections: list[Connection] = []
    if store is not None:
        try:
            connections = store.load()
        except (OSError, ValueError, TypeError):
            log.warning("connections list unreadable; sign-in walls use the catalog only")
    if not any_signed_out and not connections:
        return None
    hint_hosts = _return_hosts(url) | ({_host(previous_url)} if previous_url else set())
    for connection in connections:
        try:
            template = get_template(connection.service)
        except KeyError:
            continue
        home, _ = connection.template_urls
        if _matches(template, home, url, text, hint_hosts):
            return SignInWall(connection.label, connection.id, connection.service, _host(home))
    for template in CATALOG:
        if template.needs_base_url:
            continue
        home, _ = template.urls()
        if _matches(template, home, url, text, hint_hosts):
            return SignInWall(template.name, "", template.id, _host(home))
    # An unknown site needs both a sign-in path (case-sensitive, so an article
    # titled "/wiki/Login" is not one) and sign-in wording on the page.
    if re.search(GENERIC_SIGNED_OUT_URL, url) and SIGN_IN_WORDS.search(text):
        return SignInWall(_host(url), host=_host(url))
    if _host(url) in IDENTITY_HOSTS:
        return SignInWall(_host(url), host=_host(url))
    return None


def note_wall(wall: SignInWall, store: ConnectionStore) -> None:
    """Mark a listed connection as signed out so Conexiones shows it expired."""
    if not wall.connection_id:
        return
    try:
        store.update_status(wall.connection_id, "signed_out")
    except (OSError, ValueError, TypeError):
        log.warning("could not mark connection %s signed out", wall.connection_id)
