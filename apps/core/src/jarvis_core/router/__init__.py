"""Request router.

Tags every incoming request on two axes (difficulty x sensitivity) and chooses
a provider chain per the policy matrix. Two entry points on `Router`:

- `route(...)` — synchronous (Phase 1.4).
- `route_with_bridge(...)` — conversational-bridge dispatch (Phase 1.4.1):
  immediate fast/local reply + background `BridgeHandle` for the heavy work.
"""

from __future__ import annotations

from jarvis_core.router.bridge import (
    BridgeCallback,
    BridgeError,
    BridgeHandle,
    BridgeOutcome,
    BridgeReply,
    BridgeTimeoutError,
)
from jarvis_core.router.classifier import (
    Classification,
    Classifier,
    Difficulty,
    Sensitivity,
)
from jarvis_core.router.loader import load_router_config
from jarvis_core.router.modality import (
    Modality,
    ModalityDecision,
    select_modality,
)
from jarvis_core.router.policy import (
    Budget,
    PolicyError,
    ProviderChoice,
    ProviderMeta,
    RoutingDecision,
    RoutingMatrix,
    decide,
)
from jarvis_core.router.router import (
    ConsentRequiredError,
    Router,
    RouterError,
    RouterEvent,
)

__all__ = [
    "BridgeCallback",
    "BridgeError",
    "BridgeHandle",
    "BridgeOutcome",
    "BridgeReply",
    "BridgeTimeoutError",
    "Budget",
    "Classification",
    "Classifier",
    "ConsentRequiredError",
    "Difficulty",
    "Modality",
    "ModalityDecision",
    "PolicyError",
    "ProviderChoice",
    "ProviderMeta",
    "Router",
    "RouterError",
    "RouterEvent",
    "RoutingDecision",
    "RoutingMatrix",
    "Sensitivity",
    "decide",
    "load_router_config",
    "select_modality",
]
