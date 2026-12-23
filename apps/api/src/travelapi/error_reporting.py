"""Greške idu u Sentry ili GlitchTip, i to samo kad je zadat `SENTRY_DSN`.

Šalje se ono što bi u logu bilo ERROR: poruka, vrsta greške i mesto u kodu. Događaj se pre slanja
sastavlja iznova od dozvoljenih polja, pa zahtev, zaglavlja, kolačići i vrednosti promenljivih ne
mogu da prođu ni kad ih nova verzija biblioteke doda. Iz teksta se sklanjaju IP adrese, mejlovi,
upit iz adrese i naše tajne.
"""

from __future__ import annotations

import re
from ipaddress import ip_address
from typing import Any

import sentry_sdk
from psycopg.conninfo import conninfo_to_dict
from sentry_sdk.integrations.atexit import AtexitIntegration
from sentry_sdk.integrations.dedupe import DedupeIntegration
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.types import Event

from .config import Settings, settings

_EVENT = ("event_id", "timestamp", "platform", "level", "logger", "environment")
_EXCEPTION = ("type", "module")
_FRAME = ("filename", "function", "module", "lineno", "in_app")

_HIDDEN = "[sklonjeno]"
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_CREDENTIALS = re.compile(r"(?<=://)[^\s/@]+@")
_QUERY = re.compile(r"(?<=\S)\?[^\s'\"<>]+")
_MAYBE_IP = re.compile(r"(?<![\w.:])(?:\d{1,3}(?:\.\d{1,3}){3}|[0-9a-fA-F]*:[0-9a-fA-F:.]+)(?!\w)")


def install(config: Settings = settings) -> None:
    """Bez DSN-a ne radi ništa. Neispravan DSN obara pokretanje."""
    if not config.sentry_dsn:
        return
    secrets = _secrets(config)
    sentry_sdk.init(
        dsn=config.sentry_dsn,
        environment="production" if config.is_public else "development",
        # Lične podatke biblioteka ne šalje ni bez `send_default_pii`, koji je u sentry-sdk 2.78
        # zastareo; `data_collection` se ne zadaje, jer bi uključio prikupljanje po kategorijama.
        include_local_variables=False,
        include_source_context=False,
        max_request_body_size="never",
        max_breadcrumbs=0,
        auto_session_tracking=False,
        send_client_reports=False,
        # Integracija za FastAPI čita zahtev, pa se ne uključuje: svaka greška ionako ide u log.
        default_integrations=False,
        auto_enabling_integrations=False,
        integrations=[
            LoggingIntegration(level=None, sentry_logs_level=None),
            DedupeIntegration(),
            AtexitIntegration(callback=lambda pending, timeout: None),
        ],
        before_send=lambda event, _: _clean(event, secrets),
    )


def _secrets(config: Settings) -> list[str]:
    passwords = {
        str(conninfo_to_dict(url).get("password") or "")
        for url in (config.database_url, config.ingest_database_url)
        if url
    }
    found = {config.ingest_api_key, config.admin_api_key, *passwords}
    return sorted((secret for secret in found if secret), key=len, reverse=True)


def _clean(event: Event, secrets: list[str]) -> Event:
    """Kad ovde nešto pukne, biblioteka događaj odbacuje, pa se ništa ne šalje neočišćeno."""
    source: dict[str, Any] = dict(event)
    clean: dict[str, Any] = {key: source[key] for key in _EVENT if key in source}
    if entry := source.get("logentry"):
        text = entry.get("formatted") or entry.get("message") or ""
        clean["logentry"] = {"formatted": scrub(text, secrets)}
    if exceptions := (source.get("exception") or {}).get("values"):
        clean["exception"] = {"values": [_exception(item, secrets) for item in exceptions]}
    result: Event = clean  # type: ignore[assignment]
    return result


def _exception(item: dict[str, Any], secrets: list[str]) -> dict[str, Any]:
    frames = (item.get("stacktrace") or {}).get("frames") or []
    return {
        **{key: item.get(key) for key in _EXCEPTION},
        "value": scrub(str(item.get("value") or ""), secrets),
        "stacktrace": {"frames": [{key: frame.get(key) for key in _FRAME} for frame in frames]},
    }


def scrub(text: str, secrets: list[str]) -> str:
    for secret in secrets:
        text = text.replace(secret, _HIDDEN)
    text = _CREDENTIALS.sub(f"{_HIDDEN}@", text)
    text = _EMAIL.sub(_HIDDEN, text)
    text = _QUERY.sub(f"?{_HIDDEN}", text)
    return _MAYBE_IP.sub(_hide_ip, text)


def _hide_ip(match: re.Match[str]) -> str:
    text = match[0].rstrip(":.")
    # Adresa i port, "1.2.3.4:80", ostavljaju port; vreme "12:30:45" nije adresa.
    try:
        ip_address(text)
    except ValueError:
        return match[0]
    return _HIDDEN + match[0][len(text) :]
