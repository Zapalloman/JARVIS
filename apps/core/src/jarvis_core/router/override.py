"""Routing override — extract explicit model/backend directives from user text.

Two detection forms (in priority order):
  1. ``@alias: message`` — TUI prefix, unambiguous; strips the directive.
  2. Natural language — "usa kimi para…", "hazlo con claude code", etc.;
     preserves the original text so the LLM still sees the full intent.

The extracted ``RoutingOverride`` is consumed by the orchestrator to:
  - Use a specific provider + model instead of the router's classification.
  - Route to a specific coding-agent CLI backend.

The alias tables are the single source of truth for friendly names.  Add
entries here when new providers / models are configured.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# ── Alias tables ────────────────────────────────────────────────────────


# Maps friendly name → (provider_name_in_registry, model_id_for_api)
# Provider name must match the key in providers.yaml exactly.
MODEL_ALIASES: dict[str, tuple[str, str]] = {
    # Kimi K2
    "kimi": ("openrouter", "moonshotai/kimi-k2"),
    "kimi k2": ("openrouter", "moonshotai/kimi-k2"),
    "kimi k2.6": ("openrouter", "moonshotai/kimi-k2"),
    # Claude family (via OpenRouter)
    "haiku": ("openrouter", "anthropic/claude-haiku-4-5-20251001"),
    "claude haiku": ("openrouter", "anthropic/claude-haiku-4-5-20251001"),
    "sonnet": ("openrouter", "anthropic/claude-sonnet-4-6"),
    "claude sonnet": ("openrouter", "anthropic/claude-sonnet-4-6"),
    "opus": ("openrouter", "anthropic/claude-opus-4-7"),
    "claude opus": ("openrouter", "anthropic/claude-opus-4-7"),
    # DeepSeek
    "deepseek": ("openrouter", "deepseek/deepseek-chat-v3-0324"),
    "deepseek flash": ("openrouter", "deepseek/deepseek-chat-v3-0324"),
    # Gemini
    "gemini": ("openrouter", "google/gemini-flash-1.5"),
    "gemini flash": ("openrouter", "google/gemini-flash-1.5"),
    # GPT
    "gpt4": ("openrouter", "openai/gpt-4o"),
    "gpt-4": ("openrouter", "openai/gpt-4o"),
    "gpt 4": ("openrouter", "openai/gpt-4o"),
}

# Maps CLI alias → canonical backend name used by CodingAgentTool
CLI_ALIASES: dict[str, str] = {
    "claude code": "claude",
    "claudecode": "claude",
    "claude": "claude",
    "opencode": "opencode",
    "kimi code": "opencode",
    "kimicode": "opencode",
}

# Trigger words that indicate a routing directive (not general use of the word)
_TRIGGER_BEFORE = re.compile(
    r"\b(?:usa|utiliza|usar|hazlo\s+con|con\s+el\s+modelo|con\s+el|con|usando|"
    r"que\s+use|que\s+uses|quiero\s+que\s+uses?|pídele\s+a|pedirle\s+a|"
    r"dale\s+a|dáselo\s+a)\s*$",
    re.IGNORECASE,
)
_TRIGGER_AFTER = re.compile(
    r"^\s*(?:para\s+(?:esto|eso|procesar|analizar|pensar|calcular|hacer)|"
    r"en\s+vez\s+de|modelo|model|,|\.|$)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RoutingOverride:
    """Extracted routing directive from user text.

    When no override was detected all three override fields are None and
    ``cleaned_text`` equals the original stripped text.
    """

    model_override: str | None
    provider_override: str | None
    cli_backend: str | None
    cleaned_text: str

    @property
    def has_model(self) -> bool:
        return self.model_override is not None and self.provider_override is not None

    @property
    def has_cli(self) -> bool:
        return self.cli_backend is not None

    @property
    def active(self) -> bool:
        return self.has_model or self.has_cli


def extract_override(text: str) -> RoutingOverride:
    """Parse ``text`` for routing directives.  Never raises.

    Returns a ``RoutingOverride``; if nothing is detected all fields are
    None and ``cleaned_text`` is the stripped original.
    """
    stripped = text.strip()

    # ── 1. @alias: prefix ───────────────────────────────────────────
    at_match = re.match(r"^@([\w][\w\s\-\.]*?):\s*(.*)", stripped, re.DOTALL | re.IGNORECASE)
    if at_match:
        alias_raw = at_match.group(1).strip().lower()
        body = at_match.group(2).strip() or stripped
        return _resolve_alias(alias_raw, body)

    text_lower = stripped.lower()

    # ── 2. CLI backend (longest-match first to catch "claude code" before "claude") ──
    for cli_phrase in sorted(CLI_ALIASES, key=len, reverse=True):
        idx = text_lower.find(cli_phrase)
        if idx == -1:
            continue
        before = text_lower[max(0, idx - 25) : idx]
        after = text_lower[idx + len(cli_phrase) : idx + len(cli_phrase) + 25]
        if _TRIGGER_BEFORE.search(before) or _TRIGGER_AFTER.match(after):
            backend = CLI_ALIASES[cli_phrase]
            # Don't strip from NL text — model still understands the task.
            return RoutingOverride(
                model_override=None,
                provider_override=None,
                cli_backend=backend,
                cleaned_text=stripped,
            )

    # ── 3. Model alias (longest-match first) ────────────────────────
    for alias in sorted(MODEL_ALIASES, key=len, reverse=True):
        idx = text_lower.find(alias)
        if idx == -1:
            continue
        before = text_lower[max(0, idx - 25) : idx]
        after = text_lower[idx + len(alias) : idx + len(alias) + 25]
        if _TRIGGER_BEFORE.search(before) or _TRIGGER_AFTER.match(after):
            provider, model = MODEL_ALIASES[alias]
            return RoutingOverride(
                model_override=model,
                provider_override=provider,
                cli_backend=None,
                cleaned_text=stripped,
            )

    return RoutingOverride(
        model_override=None,
        provider_override=None,
        cli_backend=None,
        cleaned_text=stripped,
    )


def _resolve_alias(alias: str, body: str) -> RoutingOverride:
    """Resolve a validated @alias into a RoutingOverride."""
    # Try CLI aliases first (e.g. @claude: or @opencode:)
    if alias in CLI_ALIASES:
        return RoutingOverride(
            model_override=None,
            provider_override=None,
            cli_backend=CLI_ALIASES[alias],
            cleaned_text=body,
        )
    # Try model aliases
    if alias in MODEL_ALIASES:
        provider, model = MODEL_ALIASES[alias]
        return RoutingOverride(
            model_override=model,
            provider_override=provider,
            cli_backend=None,
            cleaned_text=body,
        )
    # Unknown alias — return no override (preserve original text)
    return RoutingOverride(
        model_override=None,
        provider_override=None,
        cli_backend=None,
        cleaned_text=body,
    )
