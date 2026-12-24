"""Pravilo uzrasta deteta po izvoru (ADR 0006 tačka 32, PORUKE 063 i 065).

"do 12" i "2-12" su najviše 11, osim kad izvor izričito kaže da je 12 još dete (INCLUSIVE).
Izvor koji uzrast računa na dan povratka (RETURN) dete na granici računa po starijem uzrastu.
"""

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
from travelcore.enums import (
    AccommodationKind,
    ChildAgeOn,
    PriceSlot,
    ProductKind,
    TransportType,
)
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "soleazur-grcka"
_TODAY = date(2097, 1, 1)
_START = date(2097, 7, 1)
_RULES = "SELECT child_age_upper, child_age_on FROM source WHERE slug = %(slug)s"


def _execute(query: str, **args: Any) -> list[dict[str, Any]]:
    """Pravilo izvora menja samo vlasnik baze, pa i test."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query, args)
        return cursor.fetchall() if cursor.description else []


def _rules(upper: str = "EXCLUSIVE", on: str = "DEPARTURE") -> None:
    _execute(
        "UPDATE source SET child_age_upper = %(upper)s, child_age_on = %(on)s,"
        " child_age_verdict = CASE WHEN %(upper)s = 'EXCLUSIVE' AND %(on)s = 'DEPARTURE'"
        " THEN 'NOT_STATED' ELSE 'STATED' END"
        " WHERE slug = %(slug)s",
        upper=upper,
        on=on,
        slug=_SLUG,
    )


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.search.router import today_in_belgrade

    (before,) = _execute(_RULES, slug=_SLUG)
    app.dependency_overrides[today_in_belgrade] = lambda: _TODAY
    yield TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})
    app.dependency_overrides.clear()
    _rules(before["child_age_upper"], before["child_age_on"])


def _ingest(client: TestClient) -> None:
    """Soba 1/2+1: odrasli 100 EUR, dete 2-12 na pomoćnom ležaju 40 EUR (napisano "2-12")."""
    offer = OfferIn(
        source_slug=_SLUG,
        external_id="uzrast-hanioti",
        product_kind=ProductKind.PACKAGE,
        title="Vila Uzrast",
        url="https://soleazur.rs/ponuda",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name="Vila Uzrast", kind=AccommodationKind.VILLA),
        transport_type=TransportType.BUS,
        departures=[
            DepartureIn(
                start_date=_START,
                end_date=_START + timedelta(days=10),
                transport_type=TransportType.BUS,
                prices=[
                    PriceIn(
                        room_code="1/2+1", capacity_adults=2, capacity_extra=1, amount=Decimal(100)
                    ),
                    PriceIn(
                        room_code="1/2+1",
                        capacity_adults=2,
                        capacity_extra=1,
                        slot=PriceSlot.CHILD,
                        child_age_from=2,
                        child_age_to_written=12,
                        amount=Decimal(40),
                    ),
                ],
            )
        ],
    )
    run_id = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text


def _child_age_to() -> int:
    (row,) = _execute(
        "SELECT p.child_age_to FROM price_option p JOIN offer o ON o.id = p.offer_id"
        " WHERE o.title = 'Vila Uzrast' AND p.slot = 'CHILD'"
    )
    age: int = row["child_age_to"]
    return age


def _price(client: TestClient, age: int) -> dict[str, Any]:
    response = client.get(
        "/api/search", params={"destinationSlug": "hanioti", "childAges": str(age)}
    )
    assert response.status_code == 200, response.text
    (card,) = response.json()["data"]
    price: dict[str, Any] = card["price"]
    return price


def test_napisano_2_12_je_najvise_11(client: TestClient) -> None:
    _rules("EXCLUSIVE")
    _ingest(client)
    assert _child_age_to() == 11


def test_izvor_koji_kaze_da_je_12_jos_dete(client: TestClient) -> None:
    _rules("INCLUSIVE")
    _ingest(client)
    assert _child_age_to() == 12


def test_promena_pravila_vazi_od_sledeceg_upisa_iste_ponude(client: TestClient) -> None:
    _rules("EXCLUSIVE")
    _ingest(client)
    _rules("INCLUSIVE")
    _ingest(client)  # na sajtu se ništa nije promenilo
    assert _child_age_to() == 12


def test_dete_od_tacno_12_placa_kao_odrasli(client: TestClient) -> None:
    _rules("EXCLUSIVE")
    _ingest(client)
    eleven, twelve = _price(client, 11), _price(client, 12)
    assert (eleven["totalAmount"], eleven["childPricing"]) == ("240.00", "PRICE_LIST")
    assert (twelve["totalAmount"], twelve["childPricing"]) == ("300.00", "AS_ADULT")


def test_dete_na_granici_kod_izvora_sa_danom_povratka(client: TestClient) -> None:
    """Dete od 11 na dan polaska kod izvora koji gleda dan povratka možda ima 12: cena odraslog i
    napomena. Isto dete kod izvora koji gleda dan polaska: dečja cena."""
    _rules("EXCLUSIVE", "DEPARTURE")
    _ingest(client)
    departure = _price(client, 11)
    assert (departure["totalAmount"], departure["childPricing"]) == ("240.00", "PRICE_LIST")
    assert departure["childAgeOn"] == "DEPARTURE"

    _rules("EXCLUSIVE", "RETURN")
    back = _price(client, 11)
    assert (back["totalAmount"], back["childPricing"]) == ("300.00", "AS_ADULT")
    assert back["childAgeOn"] == "RETURN"
    # Dete daleko od granice ima istu cenu, a napomena ostaje.
    assert (_price(client, 5)["totalAmount"], _price(client, 5)["childAgeOn"]) == (
        "240.00",
        "RETURN",
    )


def test_bez_dece_nema_dana_uzrasta(client: TestClient) -> None:
    _rules("EXCLUSIVE", "RETURN")
    _ingest(client)
    # I kroz solver (broj soba bez dece), ne samo kroz indeks.
    for params in ({}, {"rooms": "1"}):
        response = client.get("/api/search", params={"destinationSlug": "hanioti", **params})
        (card,) = response.json()["data"]
        assert card["price"]["childAgeOn"] is None, params


def test_ages_for() -> None:
    from travelapi.search.party import ages_for

    assert ages_for(ChildAgeOn.DEPARTURE, 2, (11, 17)) == (2, (11, 17))
    # Dete od 17 kod izvora sa danom povratka možda ima 18: plaća kao odrasli.
    assert ages_for(ChildAgeOn.RETURN, 2, (11, 17)) == (3, (12,))
