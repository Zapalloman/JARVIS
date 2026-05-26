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

# Scopes requested during the consent flow. Changing this list invalidates the
# saved token — the user re-runs google-auth. Each integration uses the
# *minimal* set that still covers its tools:
# - Gmail: `gmail.readonly` (search/read) + `gmail.compose` (create drafts AND
#   send — compose subsumes gmail.send, so we don't request send separately).
# - Drive (3d.3): `drive.readonly` only — search + read/export, no write/delete.
# None grant permanent delete or label/settings access.
DEFAULT_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/drive.readonly",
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


def _humanize_google_error(exc: Exception) -> str | None:
    """Map a googleapiclient ``HttpError`` to a user-facing fix message.

    Returns ``None`` when ``exc`` isn't a recognised Google API error, so the
    caller can re-raise it untouched.
    """
    try:
        from googleapiclient.errors import HttpError
    except ImportError:  # pragma: no cover - extra-less env
        return None
    if not isinstance(exc, HttpError):
        return None
    detail = str(exc)
    if "accessNotConfigured" in detail or "has not been used in project" in detail:
        return (
            "La API de Google necesaria no está habilitada en tu proyecto de Google Cloud. "
            "Actívala en console.cloud.google.com (APIs & Services → Library → habilita "
            "Gmail API y/o Calendar API) y reintenta en 1-2 minutos."
        )
    status = getattr(getattr(exc, "resp", None), "status", None)
    if status == 401:
        return "El token de Google expiró o fue revocado. Re-ejecuta `jarvis google-auth`."
    if status == 403:
        return f"Google rechazó la operación (403). Revisa permisos/scopes. Detalle: {detail}"
    return f"Error de la API de Google: {detail}"


def execute_request(request: Any) -> Any:
    """Run a googleapiclient request, surfacing API errors as ``GoogleAuthError``.

    Converts ``HttpError`` (e.g. API-not-enabled, expired token) into a clear,
    actionable message; the tools already translate ``GoogleAuthError`` into a
    ``ToolError``, so this gives the model/user a legible fix instead of a raw
    HTTP stack trace (or a hallucinated success).
    """
    try:
        return request.execute()
    except GoogleAuthError:
        raise
    except Exception as exc:
        msg = _humanize_google_error(exc)
        if msg is not None:
            raise GoogleAuthError(msg) from exc
        raise


def build_service(api_name: str, version: str, creds: Any) -> Any:
    """Build an authorised googleapiclient service (e.g. ('calendar','v3'))."""
    try:
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise GoogleAuthError(
            "Falta la dependencia de Google. Instala el extra: `uv sync --extra google`."
        ) from exc
    return build(api_name, version, credentials=creds, cache_discovery=False)
