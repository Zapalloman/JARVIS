"""Tests for apply_ambient_policy."""

from __future__ import annotations

import pytest

from jarvis_core.ambient.policy_hook import apply_ambient_policy
from jarvis_core.router.classifier import Classification


class TestApplyAmbientPolicy:
    def test_forces_personal_sensitive(self) -> None:
        original = Classification(
            difficulty="trivial",
            sensitivity="technical-public",
            rationale="public code question",
        )
        result = apply_ambient_policy(original)
        assert result.sensitivity == "personal-sensitive"

    def test_biometric_also_forced_to_personal_sensitive(self) -> None:
        original = Classification(
            difficulty="hard",
            sensitivity="biometric",
            rationale="speaker ID request",
        )
        result = apply_ambient_policy(original)
        assert result.sensitivity == "personal-sensitive"

    def test_preserves_difficulty(self) -> None:
        for difficulty in ("trivial", "standard", "hard"):
            original = Classification(
                difficulty=difficulty,  # type: ignore[arg-type]
                sensitivity="technical-public",
                rationale="test",
            )
            result = apply_ambient_policy(original)
            assert result.difficulty == difficulty

    def test_rationale_tagged_with_ambient(self) -> None:
        original = Classification(
            difficulty="standard",
            sensitivity="technical-public",
            rationale="neutral topic",
        )
        result = apply_ambient_policy(original)
        assert result.rationale.startswith("[ambient]")
        assert "neutral topic" in result.rationale

    def test_already_personal_sensitive_unchanged(self) -> None:
        original = Classification(
            difficulty="hard",
            sensitivity="personal-sensitive",
            rationale="email content",
        )
        result = apply_ambient_policy(original)
        assert result.sensitivity == "personal-sensitive"
        assert result.difficulty == "hard"

    def test_returns_new_object(self) -> None:
        original = Classification(
            difficulty="trivial",
            sensitivity="technical-public",
            rationale="test",
        )
        result = apply_ambient_policy(original)
        assert result is not original
