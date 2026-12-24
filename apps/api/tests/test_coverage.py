"""Izveštaj o pokrivenosti: poznati brojevi nad test bazom, a "važeće" je isto što i u pretrazi."""

from __future__ import annotations

import json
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

_TODAY = date(2097, 6, 1)
_JULY = date(2097, 7, 5)
_AUGUST = date(2097, 8, 5)
# Dani koje nijedan drugi test ne koristi, pa se njihovi redovi smeju brisati.
_MISS_DAYS = (date(2097, 4, 7), date(2097, 4, 8))
# Smeštaj koji dele dve agencije ima ime od dve reči: od jedne se ne spaja sam (ADR 0007).
_SOLEAZUR, _OKTOPOD = "soleazur-grcka", "oktopod-grcka"


def _execute(query: str, **args: Any) -> list[dict[str, Any]]:
    """Priprema testa radi pod vlasnikom baze: API nema sva ova prava."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query.encode(), args)
        return cursor.fetchall() if cursor.description else []


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.search.router import today_in_belgrade

    monkeypatch.setattr("travelapi.coverage.today_in_belgrade", lambda: _TODAY)
    app.dependency_overrides[today_in_belgrade] = lambda: _TODAY
    yield TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})
    app.dependency_overrides.clear()
    _execute("DELETE FROM search_miss WHERE day = ANY(%(days)s)", days=list(_MISS_DAYS))


def _offer(
    source: str,
    name: str,
    place: str = "Hanioti",
    starts: tuple[date, ...] = (_JULY,),
    *,
    kind: ProductKind = ProductKind.PACKAGE,
    priced: bool = True,
) -> OfferIn:
    site = "soleazur.rs" if source == _SOLEAZUR else "oktopod.rs"
    return OfferIn(
        source_slug=source,
        external_id=f"pokrivenost {name}",
        product_kind=kind,
        title=f"{name}, {place}",
        url=f"https://{site}/pokrivenost",
        destination_raw=place,
        accommodation=AccommodationIn(name=name, kind=AccommodationKind.VILLA),
        departures=[
            DepartureIn(
                start_date=start,
                end_date=start + timedelta(days=10),
                transport_type=TransportType.BUS,
                prices=[PriceIn(room_code="1/2", amount=Decimal(100))] if priced else [],
            )
            for start in starts
        ],
    )


def _ingest(client: TestClient, *offers: OfferIn) -> None:
    for offer in offers:
        slug = offer.source_slug
        run_id = client.post("/internal/runs", json={"source_slug": slug}).json()["run_id"]
        batch = IngestBatch(run_id=run_id, source_slug=slug, offers=[offer])
        result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
        assert result.json()["failed"] == 0, result.text


def _known_offers(client: TestClient) -> None:
    _ingest(
        client,
        _offer(
            _SOLEAZUR, "Vila Plava Pokrivena", starts=(_JULY, _JULY + timedelta(days=7), _AUGUST)
        ),
        _offer(_OKTOPOD, "Vila Plava Pokrivena"),
        _offer(_SOLEAZUR, "Vila Sama", "Pefkohori"),
        _offer(_SOLEAZUR, "Vila Bez Cene", "Pefkohori", priced=False),
        _offer(_SOLEAZUR, "Autobus", kind=ProductKind.TRANSPORT),
    )


def _report(capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    from travelapi.coverage import main

    capsys.readouterr()
    assert main(["--json"]) == 0
    report: dict[str, Any] = json.loads(capsys.readouterr().out)
    return report


def test_poznati_brojevi(client: TestClient, capsys: pytest.CaptureFixture[str]) -> None:
    _known_offers(client)
    report = _report(capsys)
    assert (report["offers"], report["agencies"], report["accommodations"]) == (4, 2, 3)
    assert [tuple(row.values()) for row in report["offers_by_month"]] == [
        ("Oktopod Travel", "Hanioti", "2097-07", 1),
        ("Sole Azur", "Hanioti", "2097-07", 1),  # dva polaska u julu su jedna ponuda
        ("Sole Azur", "Hanioti", "2097-08", 1),
        ("Sole Azur", "Pefkohori", "2097-07", 2),
    ]
    (shared,) = report["shared_accommodations"]
    assert (shared["name"], shared["destination"], shared["agencies"], shared["offers"]) == (
        "Vila Plava Pokrivena",
        "Hanioti",
        ["Oktopod Travel", "Sole Azur"],
        2,
    )
    assert [(r["agency"], r["title"]) for r in report["unpriced_offers"]] == [
        ("Sole Azur", "Vila Bez Cene, Pefkohori")
    ]


def _search_count(client: TestClient) -> int:
    """Sve aktivne ponude pretrage, i one bez cene za dvoje."""
    body = client.get("/api/search", params={"adults": 2}).json()
    return int(body["total"] + body["unpricedOffers"])


@pytest.mark.parametrize(
    ("change", "left"),
    [
        ("SELECT 1", 4),
        ("UPDATE departure SET sold_out_at = now() WHERE {departure}", 3),
        ("UPDATE departure SET gone_at = now() WHERE {departure}", 3),
        (
            "UPDATE departure SET start_date = '2097-05-01', end_date = '2097-05-11'"
            " WHERE {departure}",
            3,
        ),
        ("UPDATE offer SET is_active = FALSE WHERE {offer}", 3),
        ("UPDATE offer SET last_seen_at = now() - interval '97 hours' WHERE {offer}", 3),
        ("UPDATE source SET is_enabled = FALSE WHERE slug = 'oktopod-grcka'", 3),
        ("UPDATE agency SET is_active = FALSE WHERE slug = 'oktopod-travel'", 3),
    ],
)
def test_vazece_je_isto_sto_i_u_pretrazi(
    client: TestClient, capsys: pytest.CaptureFixture[str], change: str, left: int
) -> None:
    _known_offers(client)
    offer = (
        "{} = (SELECT o.id FROM offer o JOIN source s ON s.id = o.source_id"
        " WHERE s.slug = 'oktopod-grcka' AND o.external_id = 'pokrivenost Vila Plava Pokrivena')"
    )
    _execute(change.format(offer=offer.format("id"), departure=offer.format("offer_id")))
    try:
        report = _report(capsys)
        assert report["offers"] == _search_count(client) == left
        assert len(report["shared_accommodations"]) == (1 if left == 4 else 0)
    finally:
        _execute("UPDATE source SET is_enabled = TRUE WHERE slug = 'oktopod-grcka'")
        _execute("UPDATE agency SET is_active = TRUE WHERE slug = 'oktopod-travel'")


def test_klikovi_po_agenciji_i_mesecu_u_nasem_vremenu(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    _known_offers(client)
    for slug, moment in (
        ("oktopod-travel", "2096-10-15 12:00+00"),
        ("oktopod-travel", "2096-10-31 23:30+00"),  # kod nas je već novembar
        ("sole-azur", "2096-11-02 12:00+00"),
        ("sole-azur", "2096-11-03 12:00+00"),
    ):
        _execute(
            "INSERT INTO offer_click (offer_id, agency_id, created_at)"
            " SELECT o.id, a.id, %(moment)s::timestamptz FROM agency a"
            " JOIN offer o ON o.agency_id = a.id WHERE a.slug = %(slug)s ORDER BY o.id LIMIT 1",
            slug=slug,
            moment=moment,
        )
    # Klik ostaje i kad ponuda prestane da važi.
    _execute("UPDATE offer SET is_active = FALSE WHERE external_id LIKE 'pokrivenost%%'")
    report = _report(capsys)
    assert report["offers"] == 0
    assert [tuple(row.values()) for row in report["clicks"]] == [
        ("Sole Azur", "2096-11", 2),
        ("Oktopod Travel", "2096-11", 1),
        ("Oktopod Travel", "2096-10", 1),
    ]


def _add_misses() -> None:
    # Veći brojevi od svega što drugi testovi ostave, pa su ova dva mesta uvek prva.
    for slug, day, searches in (
        ("sarti", _MISS_DAYS[0], 900_000),
        ("sarti", _MISS_DAYS[1], 200_000),
        ("neos-marmaras", _MISS_DAYS[0], 1_000_000),
    ):
        _execute(
            "INSERT INTO search_miss (day, destination_id, searches)"
            " SELECT %(day)s, id, %(searches)s FROM destination WHERE slug = %(slug)s",
            slug=slug,
            day=day,
            searches=searches,
        )


def test_pretrage_bez_rezultata_se_sabiraju_po_mestu(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    _add_misses()
    first, second = _report(capsys)["searches_without_result"][:2]
    assert (first["slug"], first["searches"], first["last_day"]) == (
        "sarti",
        1_100_000,
        "2097-04-08",
    )
    assert (second["slug"], second["searches"]) == ("neos-marmaras", 1_000_000)


def test_ispis_za_coveka(client: TestClient, capsys: pytest.CaptureFixture[str]) -> None:
    from travelapi.coverage import main

    _known_offers(client)
    _add_misses()
    capsys.readouterr()
    assert main([]) == 0
    out = capsys.readouterr().out
    lines = [" ".join(line.split()) for line in out.splitlines()]
    assert "Važećih ponuda: 4, agencija: 2, smeštaja: 3" in lines
    assert "Sole Azur Pefkohori 2097-07 2" in lines
    assert "Smeštaji kod dve ili više agencija: 1" in lines
    assert "Vila Plava Pokrivena Hanioti 2 Oktopod Travel, Sole Azur" in lines
    assert "Važeće ponude bez ijedne cene: 1" in lines
    assert "Sarti 1100000 2097-04-08" in lines
    assert lines[lines.index("Klikovi ka agencijama po mesecu") + 1] == "nema"


def test_komanda_ne_moze_da_upise_u_bazu(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi import coverage

    write = "INSERT INTO search_miss (day, destination_id) SELECT '2097-04-07', min(id)"
    monkeypatch.setattr(coverage, "_MISSES", f"{write} FROM destination RETURNING day")
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        coverage.main([])
