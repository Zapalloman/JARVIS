"""Request router.

Tags every incoming request on two axes (difficulty x sensitivity) and chooses
a provider chain per the policy matrix. The synchronous router lives here;
the async "conversational-bridge" dispatch ships in Phase 1.4.1 (see
`docs/roadmap.md`).
"""

from __future__ import annotations

from jarvis_core.router.classifier import (
    Classification,
    Classifier,
    Difficulty,
    Sensitivity,
)
from jarvis_core.router.loader import load_router_config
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
    "Budget",
    "Classification",
    "Classifier",
    "ConsentRequiredError",
    "Difficulty",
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
]
