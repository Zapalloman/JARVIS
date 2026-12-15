"""Does the owner's turn ask to *read* coursework (Canvas)?

Fixed patterns, like the connection and reminder commands: the turn then gets
only the read-only Canvas tools instead of the supervised browser. Anything that
would change something (submit, upload, reply) or that asks to see the page is
left to the normal flow, where the browser and its confirmations apply.
"""

from __future__ import annotations

import re

from jarvis_core.router.modality import _fold

# The <canvas> element and the API of the same name are programming topics.
_CODE = re.compile(r"\b(?:html5?|javascript|js|css|typescript|react|python|tkinter|webgl|codigo)\b")
_NOT_READING = re.compile(
    r"\b(?:abr[eai]\w*|entra(?:r)?|navega\w*|conect\w*|desconect\w*|inicia\w* sesion|"
    r"muestr\w+ en pantalla|entrega(?:r|la|lo|me)?|sub[eai]\w*|envia\w*|manda\w*|publica\w*|"
    r"recuerda\w*|avisa\w*|agenda\w*|remind|recomiend\w*|"
    r"respond\w*|contesta\w*|borra\w*|elimina\w*|crea\w*|"
    r"open|connect|submit|upload|send|post|reply|delete|create)\b"
)
_COURSEWORK = re.compile(
    r"\bcanvas\b"
    r"|\b(?:tareas?|entregas?|pruebas?|certamen(?:es)?|controles|notas?|anuncios?|trabajos?|"
    r"programa de(?:l| la| mi)|assignments?|grades?|homework)\b.*"
    r"\b(?:de la u|en la u|universidad|ramos?|cursos?|asignaturas?|"
    r"university|class(?:es)?|courses?)\b"
    r"|\b(?:mis|my)\s+(?:ramos|cursos|asignaturas|courses)\b"
    r"|\bque\s+(?:ramos|cursos|asignaturas)\s+(?:tengo|llevo|estoy)\b"
    r"|\b(?:tareas|entregas)\s+(?:\w+\s+)?(?:pendientes?|por entregar)\b"
    r"|\bque\s+(?:tareas|entregas)\s+tengo\b"
)


def asks_about_coursework(text: str) -> bool:
    folded = _fold(text)
    if _CODE.search(folded) or _NOT_READING.search(folded):
        return False
    return _COURSEWORK.search(folded) is not None
