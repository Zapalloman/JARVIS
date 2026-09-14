"""Shared boot factories stay independent of UI modules and cloud classifiers."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from jarvis_core.llm.registry import ProviderRegistry
from jarvis_core.router.classifier import RuleBasedClassifier
from jarvis_core.router.policy import ProviderMeta, RoutingMatrix
from jarvis_core.router.semantic_classifier import HybridClassifier
from jarvis_core.runtime import MemoryCloser, make_classifier


@pytest.mark.parametrize("name", ["rule_based", "hybrid"])
def test_symbolic_classifiers_never_look_up_a_provider(name: str) -> None:
    registry = MagicMock(spec=ProviderRegistry)
    matrix = RoutingMatrix(rules={}, providers={}, classifier_provider=name)
    classifier = make_classifier(matrix, registry)
    assert isinstance(classifier, RuleBasedClassifier if name == "rule_based" else HybridClassifier)
    registry.get.assert_not_called()


def test_cloud_classifier_is_rejected_before_any_personal_text_can_leave() -> None:
    registry = MagicMock(spec=ProviderRegistry)
    matrix = RoutingMatrix(
        rules={}, providers={"cloud": ProviderMeta("cloud")}, classifier_provider="cloud"
    )
    with pytest.raises(ValueError, match="classifier must be local"):
        make_classifier(matrix, registry)
    registry.get.assert_not_called()


async def test_memory_cleanup_is_idempotent() -> None:
    engine = MagicMock(spec=AsyncEngine)
    engine.dispose = AsyncMock()
    closer = MemoryCloser(engine)
    await closer
    await closer
    engine.dispose.assert_awaited_once()
