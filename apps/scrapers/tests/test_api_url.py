"""Ključ skrepera ne sme da ode nešifrovan (bezbednost-v2 C4, ZADATAK 122).

Adresa API-ja mora biti https, osim na ovom računaru (localhost, 127.0.0.1, ::1). Preusmeravanje
se ne prati, pa ključ ne ide ni na http ni na drugi host.
"""

from __future__ import annotations

import httpx
import pytest
from pydantic import ValidationError
from travelcore.models import RunSummary

from travelscrape.core.ingest import IngestClient
from travelscrape.core.settings import Settings

_KEY = "tajni-kljuc-skrepera"
_ADMIN = "tajni-admin-kljuc"


def _settings(api_url: str) -> Settings:
    return Settings(
        _env_file=None, api_url=api_url, ingest_api_key=_KEY, admin_api_key=_ADMIN
    )


@pytest.mark.parametrize(
    "api_url",
    [
        "https://api.primer.rs",
        "https://api.primer.rs:8443/",
        "http://localhost:8080",
        "http://LOCALHOST:8080",
        "http://127.0.0.1:8080",
        "http://[::1]:8080",
    ],
)
def test_dozvoljena_adresa(api_url: str) -> None:
    assert _settings(api_url).api_url == api_url


@pytest.mark.parametrize(
    "api_url",
    [
        "http://api.primer.rs",
        "http://localhost.primer.rs",
        "http://127.0.0.1.primer.rs",
        "http://127.0.0.1@primer.rs",
        "http://localhost:8080@primer.rs",
        "https://korisnik:lozinka@api.primer.rs",
        "http://127.0.0.2:8080",
        "http://0.0.0.0:8080",
        "ftp://api.primer.rs",
        "api.primer.rs",
        "",
    ],
)
def test_odbijena_adresa_bez_kljuca_u_poruci(api_url: str) -> None:
    with pytest.raises(ValidationError) as error:
        _settings(api_url)
    message = str(error.value)
    assert "api_url" in message
    assert _KEY not in message and _ADMIN not in message
    assert "lozinka" not in message


def test_odbijena_adresa_iz_okruzenja_bez_kljuca_u_poruci(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SCRAPER_API_URL", "http://api.primer.rs")
    monkeypatch.setenv("SCRAPER_INGEST_API_KEY", _KEY)
    monkeypatch.setenv("SCRAPER_ADMIN_API_KEY", _ADMIN)
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)
    assert _KEY not in str(error.value) and _ADMIN not in str(error.value)


@pytest.mark.parametrize(
    "location",
    [
        "http://api.primer.rs/internal/runs/1/finish",  # sa https na http
        "https://zlo.primer.rs/internal/runs/1/finish",  # drugi host
    ],
)
def test_preusmeravanje_se_ne_prati(monkeypatch: pytest.MonkeyPatch, location: str) -> None:
    """httpx pri preusmeravanju na drugi host skida samo `Authorization`, ne i `X-API-Key`."""
    sent: list[httpx.Request] = []

    def handle(_transport: object, request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if request.url.host == "api.primer.rs" and request.url.scheme == "https":
            return httpx.Response(307, headers={"Location": location})
        return httpx.Response(200, json={"status": "OK"})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    summary = RunSummary(run_id=1, source_slug="primer", status="OK", force=True)
    with (
        pytest.raises(RuntimeError) as error,
        IngestClient(_settings("https://api.primer.rs")) as ingest,
    ):
        ingest.finish_run(1, summary)

    assert [str(request.url) for request in sent] == [
        "https://api.primer.rs/internal/runs/1/finish"
    ]
    assert "307" in str(error.value)
    assert _KEY not in str(error.value) and _ADMIN not in str(error.value)
