"""Connections: the services the owner signs into so Jarvis can use them.

Jarvis operates the owner's accounts through the BrowserOS browser, whose
profile keeps sessions like any browser. This package keeps the owner's list
of services (``data/connections.json``, outside the repo), checks which
sessions are still active and guides the owner through signing in. Jarvis
never stores, reads or types passwords: the owner signs in in the browser.
"""

from jarvis_core.connections.catalog import CATALOG, ServiceTemplate, get_template
from jarvis_core.connections.store import Connection, ConnectionStore

__all__ = ["CATALOG", "Connection", "ConnectionStore", "ServiceTemplate", "get_template"]
