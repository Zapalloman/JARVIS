"""Mask secrets in text read from the screen before any model sees it.

Unlike PII redaction (reversible placeholders restored in the reply), secrets
are replaced for good: no model needs a real API key to answer about a window.
Covers well-known key formats, `KEY=value` style lines whose name says it is a
secret, Bearer tokens, JWTs, private key blocks, and any literal value from
Jarvis' own `.env`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

MASK = "[SECRETO]"

# Known token formats. Kept specific so normal words and hashes in logs survive.
_TOKEN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsk-(?:ant-|proj-|or-v1-)?[A-Za-z0-9_\-]{16,}"),  # OpenAI, Anthropic, OpenRouter
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),  # GitHub
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),  # Slack
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),  # AWS access key id
    re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),  # Google API key
    re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}"),  # GitLab
    re.compile(r"\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{16,}"),  # Stripe
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),  # JWT
)

_BEARER = re.compile(r"(?i)\b(bearer|token)(\s+)([A-Za-z0-9._~+/\-]{16,}=*)")

_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)",
    re.DOTALL,
)

# NAME=value, NAME: value, export NAME="value", where NAME looks like a secret.
_SECRET_NAME = (
    r"[A-Za-z0-9_.\-]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|PWD|CREDENTIAL|AUTH)[A-Za-z0-9_.\-]*"
)
_ASSIGNMENT = re.compile(
    rf"(?i)(\b(?:export\s+)?{_SECRET_NAME}\s*[=:]\s*)(\"[^\"\n]*\"|'[^'\n]*'|(?:(?:bearer|basic|token)\s+)?[^\s\"'\n]+)"
)

_MIN_ENV_VALUE = 8


def env_secret_values(env_file: Path) -> list[str]:
    """Literal values from an env file that are long enough to be secrets."""
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    values: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        value = stripped.split("=", 1)[1].strip().strip("\"'")
        # Booleans, numbers, paths and URLs without credentials are not secrets.
        if len(value) < _MIN_ENV_VALUE or value.lower() in {"true", "false"}:
            continue
        if value.startswith(("/", "~", "http://", "https://")) and "@" not in value:
            continue
        values.append(value)
    # Longest first, so a value that contains another is masked whole.
    return sorted(set(values), key=len, reverse=True)


def mask_secrets(text: str, known_values: Iterable[str] = ()) -> tuple[str, int]:
    """Return the text with secrets masked, and how many were masked."""
    count = 0

    def _sub(pattern: re.Pattern[str], repl: str | None, value: str) -> str:
        nonlocal count

        def _replace(match: re.Match[str]) -> str:
            nonlocal count
            if repl is not None and match.group(match.lastindex or 0) == MASK:
                return match.group(0)  # already masked by an earlier rule
            count += 1
            if repl is None:
                return MASK
            return match.expand(repl)

        return pattern.sub(_replace, value)

    for value in known_values:
        if value and value in text:
            count += text.count(value)
            text = text.replace(value, MASK)
    text = _sub(_PRIVATE_KEY, None, text)
    text = _sub(_ASSIGNMENT, rf"\g<1>{MASK}", text)
    text = _sub(_BEARER, rf"\g<1>\g<2>{MASK}", text)
    for pattern in _TOKEN_PATTERNS:
        text = _sub(pattern, None, text)
    return text, count
