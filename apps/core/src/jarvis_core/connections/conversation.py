"""Owner commands about connections, by chat or voice ("conecta mi Canvas").

Recognised by fixed patterns on the owner's own turn, never by the LLM and
never from page or mail content. A sign-in only opens the service's page in
the Hub's BrowserOS and waits: the owner signs in, Jarvis types nothing.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from jarvis_core.connections import service
from jarvis_core.connections.catalog import CATALOG, ServiceTemplate, get_template
from jarvis_core.connections.store import Connection, ConnectionStore, Status
from jarvis_core.llm.base import ChatResponse
from jarvis_core.router.classifier import Classification
from jarvis_core.router.policy import ProviderChoice, RoutingDecision


@dataclass(frozen=True)
class ConnectionRequest:
    operation: Literal["sign_in", "list"]
    target: str = ""


def _fold(text: str) -> str:
    folded = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in folded if unicodedata.category(c) != "Mn")


_PREFIX = r"^(?:jarvis[, :]+)?(?:por favor[, ]+|please[, ]+)?"
_SIGN_IN = re.compile(
    _PREFIX + r"(?:re)?(?:conecta(?:me)?|vincula|connect|reconnect)\s+(?:a\s+|con\s+|to\s+)?"
    r"(?:(?:mi|mis|tu|el|la|my)\s+)?(?:cuenta\s+(?:de\s+)?|sesion\s+(?:de\s+)?|account\s+)?"
    r"(?P<target>.+?)\s*$"
    r"|"
    + _PREFIX
    + r"(?:inicia(?:me)?\s+(?:la\s+)?sesion|abre\s+(?:la\s+)?sesion|sign\s+(?:me\s+)?in)"
    r"\s+(?:en|de|a|to|into)\s+(?:(?:mi|el|la|my)\s+)?(?:cuenta\s+(?:de\s+)?)?"
    r"(?P<target2>.+?)\s*$"
)
_LIST = re.compile(
    _PREFIX + r"(?:(?:que|cuales)\s+(?:servicios|cuentas|conexiones)\s+(?:tengo|hay)\s+conectad"
    r"|(?:muestra|lista|ver|revisa|comprueba)\s+(?:mis\s+|las\s+)?conexiones"
    r"|(?:estado|status)\s+de\s+(?:mis\s+|las\s+)?conexiones"
    r"|(?:show|list|check)\s+my\s+connections)"
)


def connection_request(text: str) -> ConnectionRequest | None:
    normalized = _fold(text).strip(" ¿?¡!.")
    if _LIST.match(normalized):
        return ConnectionRequest("list")
    match = _SIGN_IN.match(normalized)
    if not match:
        return None
    target = (match.group("target") or match.group("target2") or "").strip(" .,")
    # "conecta el cargador", "conéctate a internet": only services, not anything.
    if not target or len(target) > 40 or target.startswith(("te ", "internet", "wifi", "el wifi")):
        return None
    return ConnectionRequest("sign_in", target)


def _names(template: ServiceTemplate) -> set[str]:
    return {_fold(template.id), _fold(template.name), *(_fold(a) for a in template.aliases)}


def _resolve(target: str, connections: list[Connection]) -> Connection | ServiceTemplate | None:
    want = _fold(target)
    for connection in connections:
        if want in {_fold(connection.label), connection.id}:
            return connection
    for connection in connections:
        if want in _names(get_template(connection.service)):
            return connection
    for template in CATALOG:
        if want in _names(template) or _fold(template.name).startswith(want + " "):
            return template
    return None


_LABELS: dict[Status, str] = {
    "signed_in": "conectado",
    "signed_out": "sesión cerrada o vencida",
    "unknown": "sin confirmar",
    "never": "sin comprobar",
}


def handle_connection_request(
    request: ConnectionRequest, store: ConnectionStore | None = None
) -> tuple[ChatResponse, RoutingDecision] | None:
    """Reply to an owner connection command; None when the target is not a service.

    Must run inside the event loop (a sign-in waits in a background task).
    """
    store = store or service.default_store()
    decision = RoutingDecision(
        classification=Classification("trivial", "personal-sensitive", "Owner connection command"),
        primary=ProviderChoice("connections", reason="Local connections list"),
    )
    connections = store.load()
    if request.operation == "list":
        if not connections:
            content = (
                "Aún no tienes conexiones. Agrégalas en Conexiones o di «conecta Gmail», "
                "por ejemplo."
            )
        else:
            content = "Tus conexiones:\n" + "\n".join(
                f"- {c.label}: "
                + (
                    "esperando que inicies sesión"
                    if service.is_waiting(store, c.id)
                    else _LABELS[c.status]
                )
                for c in connections
            )
        return ChatResponse(content, "connections-v1", "connections"), decision

    found = _resolve(request.target, connections)
    if found is None:
        return None  # not a service ("conecta la impresora"): the normal turn handles it
    if isinstance(found, ServiceTemplate):
        if found.needs_base_url:
            content = (
                f"Para {found.name} necesito la dirección de tu sitio (la de tu institución). "
                "Agrégalo en Conexiones con esa dirección y te abro la página para entrar."
            )
            return ChatResponse(content, "connections-v1", "connections"), decision
        found = store.add(found.id)
    started = service.start_sign_in(store, found)
    if started:
        content = (
            f"Abrí la página de inicio de sesión de {found.label} en el navegador del Hub. "
            "Entra con tu cuenta; yo no escribo contraseñas. Quedará conectado en Conexiones "
            "cuando termines."
        )
    else:
        content = (
            f"Ya tengo abierta la página de {found.label}; estoy esperando que inicies sesión."
        )
    return ChatResponse(content, "connections-v1", "connections"), decision
