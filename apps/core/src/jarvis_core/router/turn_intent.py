"""Owner turn contract for browser routing; references require observed context.

This conservative first resolver handles explicit operations/negation in ES/EN.
A semantic signal may nominate a new task, never override negation or supply a
missing referent. It does not infer authority from old assistant prose.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from jarvis_core.router.modality import _fold

Operation = Literal["chat", "blocked", "clarify", "inspect", "open", "read", "browse"]


@dataclass(frozen=True)
class TurnIntent:
    operation: Operation
    target: str = ""
    reference: bool = False
    question: str = ""
    query: str = ""
    expected_url: str = ""
    search_site: str = ""
    require_open: bool = False
    require_item: bool = False
    unsupported_steps: bool = False
    select_item: bool = False

    @property
    def browser(self) -> bool:
        return self.operation in {"inspect", "open", "read", "browse"}


def resolve_turn_intent(
    text: str,
    *,
    has_context: bool = False,
    has_target: bool = False,
    semantic_browser: bool = False,
) -> TurnIntent:
    folded = _fold(text).strip(" ¿?!.")
    # A prohibition wins even when a classifier/embedding says "browser".
    if re.search(
        r"\b(?:no|don't|do not|never)\s+(?:abras?|abrir|entres?|navegues?|"
        r"hagas?\s+clic|envies?|borres?|open|click|browse|send|delete)\b",
        folded,
    ):
        return TurnIntent("blocked")
    if folded in {"para", "detente", "cancela", "cancelar", "stop", "cancel"}:
        return TurnIntent("blocked")
    if re.fullmatch(r"(?:abre )?el (?:anterior|siguiente)|open the (?:previous|next) one", folded):
        return TurnIntent(
            "clarify",
            reference=True,
            question="¿Cuál de los elementos quieres abrir? Indícame su nombre.",
        )
    compound_reference = bool(
        re.fullmatch(
            r"(?:abrelo|abrela|open it) (?:y|and) "
            r"(?:leelo|leela|leemelo|read it)(?: aloud| en voz alta)?",
            folded,
        )
    )
    reference = compound_reference or bool(
        re.fullmatch(
            r"(?:por favor\s+)?(?:abrelo|abrela|abremelo|abremela|muestramelo|muestralo|"
            r"leelo|leela|leemelo|leemela|continua|sigue|el anterior|el siguiente|"
            r"abre (?:ese|esa|el anterior|el siguiente)|open (?:it|that|the previous one)|"
            r"read (?:it|that)(?: aloud)?|continue)(?:\s+(?:en voz alta|por favor|please))?",
            folded,
        )
    )
    if reference:
        if not has_context or not has_target:
            return TurnIntent(
                "clarify",
                reference=True,
                question="¿Qué elemento quieres que abra o lea? Indícame cuál.",
            )
        operation: Operation = (
            "read" if compound_reference or folded.startswith(("lee", "read")) else "open"
        )
        if folded in {"continua", "sigue", "continue"}:
            operation = "browse"
        return TurnIntent(operation, reference=True, require_open=compound_reference)
    # Explanations about a browser/mail are not requests to operate it.
    if re.match(r"(?:que es|como funciona|explica|explicame|what is|how does|explain)\b", folded):
        return TurnIntent("chat")
    if re.search(r"\b(?:muestrame en pantalla|show me in the browser)\b", folded):
        return TurnIntent("browse", target=text)
    site = bool(
        re.search(
            r"\b(?:gmail|correo|inbox|email|youtube|navegador|browser|"
            r"calendario|calendar|pagina|website|webpage)\b|https?://",
            folded,
        )
    )
    if site or semantic_browser:
        match_url = re.search(r"https?://[^\s<>\"]+", text)
        expected_url = match_url.group().rstrip(".,;!?)") if match_url else ""
        # Playing an item ("pon el último video") means opening it, not just naming it.
        opens = bool(
            re.search(
                r"\b(?:abre\w*|abrir|open|entra|navigate|go to|pon|ponme|reproduce\w*|play)\b",
                folded,
            )
        )
        item = bool(re.search(r"\b(?:ultimo|ultima|latest|last)\b", folded))
        search = re.search(r"\b(?:busca|buscar|search for|search)\s+(.+)", folded)
        if search:
            parts = re.split(
                r"\s+(?:y|and|then|luego)\s+(?=abre|lee|reproduce|envia|borra|open|read|play|send|delete)",
                search.group(1),
                maxsplit=1,
            )
            return TurnIntent(
                "browse",
                target=text,
                query=parts[0].strip('"'),
                expected_url=expected_url,
                search_site="youtube" if re.search(r"\byoutube\b", folded) else "",
                unsupported_steps=len(parts) > 1,
            )
        if re.search(r"\b(?:lee\w*|read|leer|resume|summarize)\b", folded):
            return TurnIntent(
                "read",
                target=text,
                expected_url=expected_url,
                require_open=opens,
                require_item=item,
            )
        if opens:
            return TurnIntent("open", target=text, expected_url=expected_url, require_item=item)
        if re.search(r"\b(?:ultimo|ultima|latest|last|cual|which)\b", folded):
            extra = bool(
                re.search(
                    r"\b(?:y|and|then|luego)\s+(?:envia\w*|borra\w*|elimina\w*|send|delete|pay|paga\w*)\b",
                    folded,
                )
            )
            return TurnIntent(
                "inspect",
                target=text,
                expected_url=expected_url,
                select_item=item,
                unsupported_steps=extra,
            )
        if re.search(r"\b(?:abre\w*|abrir|open|muestra\w*|entra|navigate|go to)\b", folded):
            return TurnIntent("open", target=text, expected_url=expected_url)
        # Filling a form on a named page/URL is a browser task even when the
        # semantic vote abstains ("rellena el formulario de <url> …").
        if (
            semantic_browser
            or re.search(r"\b(?:busca|search|find|revisa|check)\b", folded)
            or re.search(r"\b(?:rellena|llena|completa|fill)\b.*\b(?:formulario|form)\b", folded)
        ):
            return TurnIntent("browse", target=text)
    return TurnIntent("chat")
