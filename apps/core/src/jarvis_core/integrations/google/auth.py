"""Google OAuth2 (installed-app) helper.

Open-source friendly auth: each user creates their own OAuth *desktop* client
in Google Cloud Console (no shared secret can ship in an OSS repo), drops the
``credentials.json`` into ``secrets/``, and runs ``jarvis google-auth`` once.
The resulting token is cached locally and refreshed automatically. Personal
data flows only between this host and Google — no third party (per ADR 0004).

Google libraries are imported lazily so `jarvis-core` works without the
``google`` extra installed; the tools raise a clear setup error at call time.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

# Scopes requested during the consent flow. Drive scopes get appended when 3d.3
# lands. Changing this list invalidates the saved token — the user re-runs
# google-auth. Gmail uses the *minimal* set that still covers the 4 tools:
# `gmail.readonly` (search/read) + `gmail.compose` (create drafts AND send —
# compose subsumes gmail.send, so we don't request send separately). Neither
# grants permanent delete or label/settings access.
DEFAULT_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
)


class GoogleAuthError(RuntimeError):
    """Raised when Google credentials are missing, invalid, or unauthorised.

    The message is user-facing and should say exactly how to fix it.
    """


def _setup_hint(credentials_path: Path) -> str:
    return (
        f"Google no está configurado. Coloca el OAuth client en {credentials_path} "
        "y ejecuta `jarvis google-auth`. Guía: docs/setup/google-integration.md."
    )


def load_credentials(
    credentials_path: Path,
    token_path: Path,
    scopes: tuple[str, ...] = DEFAULT_SCOPES,
) -> Any:
    """Load cached credentials, refreshing them if expired.

    Does NOT trigger the interactive consent flow — that is `run_oauth_flow`,
    invoked once by the ``jarvis google-auth`` command. Raises
    `GoogleAuthError` with a fix-it message when no usable token exists.
    Returns a ``google.oauth2.credentials.Credentials`` (typed ``Any`` since
    google-auth ships no usable stubs).
    """
    if not token_path.exists():
        raise GoogleAuthError(_setup_hint(credentials_path))

    try:
        # importlib (vs `from ... import`) so mypy treats these untyped google
        # symbols as Any instead of flagging untyped-calls in a typed context.
        creds_mod: Any = importlib.import_module("google.oauth2.credentials")
        requests_mod: Any = importlib.import_module("google.auth.transport.requests")
    except ImportError as exc:  # pragma: no cover - exercised via extra-less envs
        raise GoogleAuthError(
            "Falta la dependencia de Google. Instala el extra: `uv sync --extra google`."
        ) from exc

    creds = creds_mod.Credentials.from_authorized_user_file(str(token_path), list(scopes))
    if creds.valid:
        return creds
    if creds.expired and creds.refresh_token:
        creds.refresh(requests_mod.Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")
        return creds
    raise GoogleAuthError(
        "El token de Google es inválido o fue revocado. Re-ejecuta `jarvis google-auth`."
    )


def run_oauth_flow(
    credentials_path: Path,
    token_path: Path,
    scopes: tuple[str, ...] = DEFAULT_SCOPES,
) -> None:
    """Run the one-time interactive consent flow and persist the token.

    Opens a local browser, the user grants access, and the token is written to
    ``token_path`` (under gitignored ``secrets/``). Idempotent: re-running
    re-authorises and overwrites the token.
    """
    if not credentials_path.exists():
        raise GoogleAuthError(_setup_hint(credentials_path))

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        raise GoogleAuthError(
            "Falta la dependencia de Google. Instala el extra: `uv sync --extra google`."
        ) from exc

    flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), list(scopes))
    creds = flow.run_local_server(port=0)
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(creds.to_json(), encoding="utf-8")


def build_service(api_name: str, version: str, creds: Any) -> Any:
    """Build an authorised googleapiclient service (e.g. ('calendar','v3'))."""
    try:
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise GoogleAuthError(
            "Falta la dependencia de Google. Instala el extra: `uv sync --extra google`."
        ) from exc
    return build(api_name, version, credentials=creds, cache_discovery=False)
