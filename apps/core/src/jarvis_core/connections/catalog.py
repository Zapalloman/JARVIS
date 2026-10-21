"""Built-in catalog of services Jarvis can use through the browser.

Generic and identical for every install: no account names or personal data.
Each template says where the signed-in home is, where to sign in, and how to
recognise a signed-out session (redirect to a sign-in URL, or sign-in text on
the page for services that keep the same URL, such as WhatsApp's QR screen).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Redirect targets that always mean "not signed in", whatever the service.
GENERIC_SIGNED_OUT_URL = (
    r"accounts\.google\.com/(?:v3/)?signin|accounts\.google\.com/ServiceLogin"
    r"|login\.microsoftonline\.com|login\.live\.com"
    r"|/(?:login|signin|sign-in|sign_in|log-in)(?:[/?#.]|$)"
)


@dataclass(frozen=True)
class ServiceTemplate:
    id: str
    name: str
    category: str
    home_url: str
    login_url: str
    signed_out_url: str = ""
    signed_out_text: str = ""
    # Institution-hosted services (Canvas, Moodle) need the owner's base URL;
    # ``{base}`` in the URLs is replaced with it.
    needs_base_url: bool = False
    aliases: tuple[str, ...] = field(default_factory=tuple)

    def urls(self, base_url: str = "") -> tuple[str, str]:
        base = base_url.rstrip("/")
        return self.home_url.format(base=base), self.login_url.format(base=base)

    def is_signed_out(self, url: str, page_text: str = "") -> bool:
        """True when the observed page is a sign-in screen for this service."""
        patterns = [GENERIC_SIGNED_OUT_URL] + ([self.signed_out_url] if self.signed_out_url else [])
        if any(re.search(p, url, re.IGNORECASE) for p in patterns):
            return True
        return bool(
            self.signed_out_text and re.search(self.signed_out_text, page_text, re.IGNORECASE)
        )


CATALOG: tuple[ServiceTemplate, ...] = (
    ServiceTemplate(
        "gmail",
        "Gmail",
        "Correo",
        "https://mail.google.com/mail/u/0/#inbox",
        "https://accounts.google.com/ServiceLogin?service=mail&continue=https://mail.google.com/mail/",
        signed_out_url=r"workspace\.google\.com/.*gmail",
        aliases=("correo", "google mail"),
    ),
    ServiceTemplate(
        "outlook",
        "Outlook",
        "Correo",
        "https://outlook.office.com/mail/",
        "https://outlook.office.com/mail/",
        signed_out_url=r"outlook\.live\.com/owa/\?nlp|microsoft\.com/.*/outlook",
        aliases=("hotmail", "office 365", "microsoft 365"),
    ),
    ServiceTemplate(
        "google_calendar",
        "Google Calendar",
        "Agenda",
        "https://calendar.google.com/calendar/u/0/r",
        "https://accounts.google.com/ServiceLogin?service=cl&continue=https://calendar.google.com/calendar/",
        signed_out_url=r"workspace\.google\.com/.*calendar",
        aliases=("calendario", "calendar"),
    ),
    ServiceTemplate(
        "canvas",
        "Canvas",
        "Estudios",
        "{base}/",
        "{base}/login",
        needs_base_url=True,
    ),
    ServiceTemplate(
        "moodle",
        "Moodle",
        "Estudios",
        "{base}/my/",
        "{base}/login/index.php",
        signed_out_url=r"/login/index\.php",
        needs_base_url=True,
    ),
    ServiceTemplate(
        "youtube",
        "YouTube",
        "Música y video",
        "https://www.youtube.com/feed/you",
        "https://accounts.google.com/ServiceLogin?service=youtube&continue=https://www.youtube.com/",
        signed_out_text=r'(?:link|button) "(?:Sign in|Acceder|Iniciar sesión)"',
    ),
    ServiceTemplate(
        "spotify",
        "Spotify",
        "Música y video",
        "https://open.spotify.com/",
        "https://accounts.spotify.com/login",
        signed_out_text=r'(?:link|button) "(?:Log in|Iniciar sesión)"',
    ),
    ServiceTemplate(
        "whatsapp",
        "WhatsApp Web",
        "Mensajería",
        "https://web.whatsapp.com/",
        "https://web.whatsapp.com/",
        signed_out_text=(
            r"(?:Scan (?:the )?QR|Escanea el código|Steps to log in|Pasos para iniciar sesión"
            r"|Log in with phone number|Iniciar sesión con número)"
        ),
    ),
    ServiceTemplate(
        "instagram",
        "Instagram",
        "Redes sociales",
        "https://www.instagram.com/",
        "https://www.instagram.com/accounts/login/",
        signed_out_url=r"instagram\.com/accounts/(?:login|emailsignup)",
    ),
    ServiceTemplate(
        "x",
        "X (Twitter)",
        "Redes sociales",
        "https://x.com/home",
        "https://x.com/i/flow/login",
        signed_out_url=r"x\.com/i/flow/(?:login|signup)|x\.com/?(?:\?|$)",
        aliases=("twitter",),
    ),
    ServiceTemplate(
        "linkedin",
        "LinkedIn",
        "Redes sociales",
        "https://www.linkedin.com/feed/",
        "https://www.linkedin.com/login",
        signed_out_url=r"linkedin\.com/(?:authwall|uas/login|checkpoint)",
    ),
    ServiceTemplate(
        "notion",
        "Notion",
        "Productividad",
        "https://www.notion.so/",
        "https://www.notion.so/login",
        signed_out_url=r"notion\.(?:so|com)/(?:product|login|signup)",
    ),
    ServiceTemplate(
        "github",
        "GitHub",
        "Productividad",
        "https://github.com/settings/profile",
        "https://github.com/login",
    ),
)

CUSTOM = ServiceTemplate("custom", "Otro sitio", "Otros", "{base}", "{base}", needs_base_url=True)

_BY_ID = {t.id: t for t in (*CATALOG, CUSTOM)}


def get_template(service_id: str) -> ServiceTemplate:
    try:
        return _BY_ID[service_id]
    except KeyError:
        raise KeyError(f"unknown service {service_id!r}") from None
