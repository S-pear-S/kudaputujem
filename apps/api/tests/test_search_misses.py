"""Broj pretraga bez rezultata po danu i odredištu (I3), bez oznake posetioca."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from travelcore.enums import AccommodationKind, ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "soleazur-grcka"
# Dan koji nijedan drugi test ne koristi, pa se njegovi redovi smeju brisati.
_DAY = date(2097, 3, 3)


def _execute(query: str, **args: Any) -> list[dict[str, Any]]:
    """Čitanje i čišćenje rade pod vlasnikom baze."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query, args)
        return cursor.fetchall() if cursor.description else []


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.search.router import today_in_belgrade

    _execute("DELETE FROM search_miss WHERE day = %(day)s", day=_DAY)
    app.dependency_overrides[today_in_belgrade] = lambda: _DAY
    yield TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})
    app.dependency_overrides.clear()
    _execute("DELETE FROM search_miss WHERE day = %(day)s", day=_DAY)


def _misses() -> dict[str, int]:
    rows = _execute(
        "SELECT d.slug, m.searches FROM search_miss m JOIN destination d ON d.id = m.destination_id"
        " WHERE m.day = %(day)s",
        day=_DAY,
    )
    return {row["slug"]: row["searches"] for row in rows}


def _search(client: TestClient, **params: object) -> dict[str, Any]:
    response = client.get("/api/search", params={k: str(v) for k, v in params.items()})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _ingest(client: TestClient) -> None:
    start = _DAY + timedelta(days=100)
    offer = OfferIn(
        source_slug=_SLUG,
        external_id="promasaj-hanioti",
        product_kind=ProductKind.PACKAGE,
        title="Vila Promasaj",
        url="https://soleazur.rs/ponuda",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name="Vila Promasaj", kind=AccommodationKind.VILLA),
        transport_type=TransportType.BUS,
        departures=[
            DepartureIn(
                start_date=start,
                end_date=start + timedelta(days=10),
                transport_type=TransportType.BUS,
                prices=[PriceIn(room_code="1/2", amount=Decimal(100), currency="EUR")],
            )
        ],
    )
    run_id = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text


def test_pretraga_bez_rezultata_se_broji_po_odredistu_i_danu(client: TestClient) -> None:
    assert _search(client, destinationSlug="neos-marmaras")["total"] == 0
    _search(client, destinationSlug="pefkohori")
    assert _misses() == {"neos-marmaras": 1, "pefkohori": 1}


def test_posetilac_se_broji_jednom_po_mestu_i_danu(client: TestClient) -> None:
    """Isti posetilac (ista adresa, od IPv6 mreža /64) broji se jednom po mestu i danu, i kad
    traži po slugu pa po broju mesta (bezbednost-v2 A5). Drugi posetilac se broji posebno."""
    from travelapi.app import app
    from travelapi.search.router import today_in_belgrade

    (row,) = _execute("SELECT id FROM destination WHERE slug = 'neos-marmaras'")
    app.dependency_overrides[today_in_belgrade] = lambda: _DAY

    def visitor(address: str) -> TestClient:
        return TestClient(app, client=(address, 50000))

    for _ in range(3):
        _search(visitor("2001:db8:1:1::1"), destinationSlug="neos-marmaras")
    _search(visitor("2001:db8:1:1::2"), destinationId=row["id"])
    assert _misses() == {"neos-marmaras": 1}
    _search(visitor("2001:db8:1:2::1"), destinationSlug="neos-marmaras")
    _search(visitor("198.51.100.7"), destinationSlug="neos-marmaras")
    assert _misses() == {"neos-marmaras": 3}


def test_po_id_odredista_isto(client: TestClient) -> None:
    (row,) = _execute("SELECT id FROM destination WHERE slug = 'neos-marmaras'")
    _search(client, destinationId=row["id"])
    assert _misses() == {"neos-marmaras": 1}


def test_ne_broji_se_pretraga_sa_rezultatom_bez_odredista_ni_druga_strana(
    client: TestClient,
) -> None:
    _ingest(client)
    assert _search(client, destinationSlug="hanioti")["total"] == 1
    assert _search(client)["total"] == 1
    _search(client, destinationSlug="neos-marmaras", page=2)
    assert _misses() == {}


def test_broji_se_i_odgovor_iz_kesa(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Drugi posetilac dobija odgovor iz keša, a ipak se broji."""
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.response_cache import cache

    monkeypatch.setattr(settings, "response_cache_seconds", 1500)
    cache.clear()
    try:
        for address in ("198.51.100.1", "198.51.100.2", "198.51.100.3"):
            _search(TestClient(app, client=(address, 50000)), destinationSlug="neos-marmaras")
    finally:
        cache.clear()
    assert _misses() == {"neos-marmaras": 3}


@pytest.mark.parametrize(
    "headers",
    [
        {"User-Agent": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"},
        {"User-Agent": ""},
        {"Sec-Purpose": "prefetch;prerender"},
        {"Purpose": "prefetch"},
    ],
)
def test_robot_i_ucitavanje_unapred_se_ne_broje(
    client: TestClient, headers: dict[str, str], caplog: pytest.LogCaptureFixture
) -> None:
    """Isto pravilo kao za klik (`visitor.is_visit`). Čovek sa iste adrese se posle toga broji, i
    kad mu odgovori keš koji je napunio robot."""
    from travelapi.config import settings
    from travelapi.response_cache import cache

    with pytest.MonkeyPatch.context() as patch, caplog.at_level("DEBUG"):
        patch.setattr(settings, "response_cache_seconds", 1500)
        cache.clear()
        try:
            url = "/api/search?destinationSlug=neos-marmaras"
            robot = client.get(url, headers=headers)
            assert _misses() == {}
            patch.setattr("travelapi.search.service.search", None)  # dalje odgovara samo keš
            person = client.get(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0)"})
        finally:
            cache.clear()
    assert _misses() == {"neos-marmaras": 1}
    assert (robot.status_code, robot.content) == (200, person.content)
    assert robot.headers.items() == person.headers.items()
    assert "Googlebot" not in caplog.text
    assert "Windows NT" not in caplog.text


def test_upis_nema_nista_o_posetiocu() -> None:
    columns = _execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'search_miss'"
        " ORDER BY ordinal_position"
    )
    assert [c["column_name"] for c in columns] == ["day", "destination_id", "searches"]
