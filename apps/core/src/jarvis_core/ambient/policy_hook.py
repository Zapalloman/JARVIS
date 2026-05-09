"""Ambient routing policy hook.

Overrides the router's classification result for any ambient-mode request:
ALL ambient content is treated as `personal-sensitive`, regardless of the
original topic classification.

Rationale (ADR 0004 + 0011):
- Ambient transcripts contain real human voices in private settings
  (meetings, calls, conversations). Even if the *topic* appears public
  (e.g. discussing a news article), the *context* — who said what, with
  whom, when — is inherently personal.
- Forcing `personal-sensitive` triggers the strict-local policy:
  JARVIS_STRICT_LOCAL_FOR_PERSONAL=true (default) keeps ambient content
  off cloud providers.
- Cloud egress is only allowed with explicit per-session consent
  + PII redaction (Phase 1.4.2).

Usage:
    classification = classifier.classify(text)
    if in_ambient_mode:
        classification = apply_ambient_policy(classification)
    decision = router.route(messages, classification=classification)
"""

from __future__ import annotations

from jarvis_core.router.classifier import Classification


def apply_ambient_policy(classification: Classification) -> Classification:
    """Return a copy of *classification* with sensitivity forced to personal-sensitive."""
    return Classification(
        difficulty=classification.difficulty,
        sensitivity="personal-sensitive",
        rationale=f"[ambient] {classification.rationale}",
    )
