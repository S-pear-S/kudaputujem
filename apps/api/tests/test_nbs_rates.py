"""Kurs NBS: lista se čita strogo, a kad nešto ne valja ostaje prethodni kurs.

Fixture je isečak prave strane, sa šest valuta.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path

import httpx
import psycopg
import pytest

from travelapi.config import settings
from travelapi.pricing import nbs

_PAGE = (Path(__file__).parent / "fixtures" / "nbs_srednji_kurs.html").read_text(encoding="utf-8")
_PUBLISHED = date(2026, 12, 18)
_TODAY = date(2026, 12, 20)
DATABASE_URL = os.environ.get("DATABASE_URL", "")
needs_database = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")
# Kurs upisuje komanda koju pokreće vlasnik baze (`python -m travelapi.pricing.nbs`), ne API.
pytestmark = pytest.mark.database_owner


def test_cita_listu() -> None:
    result = nbs.parse(_PAGE)
    assert result.published == _PUBLISHED
    assert {currency: str(rate) for currency, rate in result.rates.items()} == {
        "EUR": "117.7860",
        "HUF": "0.321846",  # kurs na listi važi za 100 forinti
        "CHF": "126.6925",
        "GBP": "140.4388",
        "USD": "109.7010",
        "BAM": "60.2230",
    }


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("117,7860", "117.7860"),
        ("117,7860", "117,78"),
        ("117,7860", "1.117,7860"),
        ("117,7860", ""),
        ("117,7860", "0,0000"),
        ("<td>100</td>", "<td>sto</td>"),
        ("<td>EUR</td>", "<td>USD</td>"),
        ("<td>EUR</td>", "<td>XXX</td>"),
        ("<td>EUR</td>", ""),
        ("18.12.2026.", "31.02.2026."),
        ("18.12.2026.", ""),
        ("<th>", "<th>x"),
        (_PAGE, "<html><body>Vaš zahtev je blokiran</body></html>"),
        (_PAGE, ""),
    ],
)
def test_sumnjiva_strana_se_odbija_cela(old: str, new: str) -> None:
    page = _PAGE.replace(old, new)
    assert page != _PAGE
    with pytest.raises(nbs.RateListError):
        nbs.parse(page)


Stored = Callable[[], dict[tuple[str, str], str]]


@pytest.fixture
def stored() -> Iterator[Stored]:
    """Kursevi u bazi. Tabela je pre testa prazna i posle njega se prazni."""

    def read() -> dict[tuple[str, str], str]:
        with psycopg.connect(DATABASE_URL) as conn:
            rows = conn.execute("SELECT rate_date, currency, rate_rsd FROM exchange_rate")
            return {(str(day), currency): str(rate) for day, currency, rate in rows}

    assert read() == {}
    yield read
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute("DELETE FROM exchange_rate")


class _Nbs:
    def __init__(self, page: str = _PAGE, status: int = 200) -> None:
        self.requests: list[httpx.Request] = []
        self.page = page
        self.status = status
        self.error: Exception | None = None

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return httpx.Response(self.status, text=self.page)


@needs_database
def test_kurs_se_upisuje_i_vazi(stored: Stored) -> None:
    from travelapi import db
    from travelapi.pricing.exchange import latest_rate

    site = _Nbs()
    nbs.update(site.client(), _TODAY)
    assert len(site.requests) == 1
    assert stored()[("2026-12-18", "EUR")] == "117.786000"
    assert stored()[("2026-12-18", "HUF")] == "0.321846"
    with db.transaction() as conn:
        rate = latest_rate(conn, "EUR")
    assert rate is not None
    assert (str(rate.rsd), rate.published, rate.source.value) == ("117.786000", _PUBLISHED, "NBS")


@needs_database
def test_danasnja_lista_se_ne_trazi_ponovo(stored: Stored) -> None:
    site = _Nbs()
    nbs.update(site.client(), _PUBLISHED)
    nbs.update(site.client(), _PUBLISHED)
    assert len(site.requests) == 1


@needs_database
@pytest.mark.parametrize(
    "site",
    [
        _Nbs(status=500),
        _Nbs(status=302),
        _Nbs(page="<html>Pristup blokiran!</html>"),
        _Nbs(page=_PAGE + "x" * nbs._MAX_BYTES),
        _Nbs(page=_PAGE.replace("117,7860", "1177,8600")),
        _Nbs(page=_PAGE.replace("18.12.2026.", "21.12.2026.")),
    ],
    ids=["500", "302", "blokada", "prevelik", "deset-puta-veci", "buducnost"],
)
def test_kad_nbs_ne_valja_ostaje_prethodni_kurs(stored: Stored, site: _Nbs) -> None:
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute(
            "INSERT INTO exchange_rate (rate_date, currency, rate_rsd)"
            " VALUES ('2026-12-17', 'EUR', 117.5)"
        )
    with pytest.raises(nbs.RateListError):
        nbs.update(site.client(), _TODAY)
    assert len(site.requests) == 1  # bez ponavljanja
    assert stored() == {("2026-12-17", "EUR"): "117.500000"}


@needs_database
def test_kad_mreza_ne_radi_komanda_javlja_gresku(
    stored: Stored, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    site = _Nbs()
    site.error = httpx.ConnectTimeout("rok")
    monkeypatch.setattr(settings, "nbs_rates_enabled", True)
    monkeypatch.setattr(nbs, "_client", site.client)
    assert nbs.main() == 1
    assert "ostaje prethodni: NBS ne odgovara (ConnectTimeout)" in caplog.text
    assert stored() == {}


def test_bez_odobrenja_nema_zahteva(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_client() -> httpx.Client:
        raise AssertionError("zahtev bez odobrenja")

    assert settings.nbs_rates_enabled is False
    monkeypatch.setattr(nbs, "_client", no_client)
    assert nbs.main() == 1


def test_predstavlja_se_i_ima_rok() -> None:
    with nbs._client() as client:
        assert client.headers["User-Agent"] == "kudaputujem-kurs/1.0"
        assert client.timeout == httpx.Timeout(20)
        assert not client.follow_redirects
