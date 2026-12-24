"""Deca zadata samo brojem, kao u formi na sajtu (ADR 0006 tačka 34, ZADATAK 112).

Uzrast nije poznat, pa se svako dete računa kao dete od 11 godina na dan polaska, po pravilu
izvora: kod "2-12" to je dečja cena, a kod "2-10" cena odraslog. Dan povratka ne pomera uzrast.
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
from travelcore.enums import AccommodationKind, PriceSlot, ProductKind, TransportType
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


def _ingest(client: TestClient, written_upper: int) -> int:
    """Soba 1/2+1: odrasli 100 EUR, dete "2-<written_upper>" na pomoćnom ležaju 40 EUR."""
    offer = OfferIn(
        source_slug=_SLUG,
        external_id="broj-dece-hanioti",
        product_kind=ProductKind.PACKAGE,
        title="Vila Broj Dece",
        url="https://soleazur.rs/ponuda",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name="Vila Broj Dece", kind=AccommodationKind.VILLA),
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
                        child_age_to_written=written_upper,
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
    (row,) = _execute("SELECT id FROM offer WHERE title = 'Vila Broj Dece'")
    offer_id: int = row["id"]
    return offer_id


def _price(client: TestClient, **party: str) -> dict[str, Any]:
    response = client.get("/api/search", params={"destinationSlug": "hanioti", **party})
    assert response.status_code == 200, response.text
    (card,) = response.json()["data"]
    price: dict[str, Any] = card["price"]
    return price


def test_dete_bez_uzrasta_placa_kao_dete_od_11(client: TestClient) -> None:
    _rules("EXCLUSIVE")
    _ingest(client, written_upper=12)
    price = _price(client, children="1")
    assert (price["totalAmount"], price["childPricing"]) == ("240.00", "PRICE_LIST")
    assert price["childAges"] == [11]
    assert price["assumedChildAge"] == 11
    # Isto kao dete od 11 zadato uzrastom.
    assert _price(client, childAges="11")["totalAmount"] == "240.00"


def test_kod_pravila_2_10_dete_bez_uzrasta_placa_kao_odrasli(client: TestClient) -> None:
    _rules("EXCLUSIVE")
    _ingest(client, written_upper=10)
    price = _price(client, children="1")
    assert (price["totalAmount"], price["childPricing"]) == ("300.00", "AS_ADULT")
    assert price["assumedChildAge"] == 11


def test_dan_povratka_ne_pomera_dete_bez_uzrasta(client: TestClient) -> None:
    """Uzrast nije poznat, pa ni rođendan tokom boravka: bez pomeranja i bez te napomene."""
    _rules("EXCLUSIVE", "RETURN")
    _ingest(client, written_upper=12)
    price = _price(client, children="1")
    assert (price["totalAmount"], price["childPricing"]) == ("240.00", "PRICE_LIST")
    assert price["childAgeOn"] is None
    # Dete od 11 zadato uzrastom i dalje se pomera (ADR 0006 tačka 32).
    exact = _price(client, childAges="11")
    assert (exact["totalAmount"], exact["childAgeOn"]) == ("300.00", "RETURN")
    assert exact["assumedChildAge"] is None


def test_vise_dece_bez_uzrasta(client: TestClient) -> None:
    """Dvoje dece u sobi 2+1 ne staje, pa nema cene; jedno staje (proverava da broj važi)."""
    _rules("EXCLUSIVE")
    _ingest(client, written_upper=12)
    response = client.get(
        "/api/search", params={"destinationSlug": "hanioti", "children": "2", "rooms": "1"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"] == []


def test_detalji_i_poredjenje_primaju_broj_dece(client: TestClient) -> None:
    _rules("EXCLUSIVE")
    offer_id = _ingest(client, written_upper=12)
    details = client.get(f"/api/offers/{offer_id}", params={"children": "1"})
    assert details.status_code == 200, details.text
    (departure,) = details.json()["departures"]
    estimate = departure["estimate"]
    assert (estimate["totalAmount"], estimate["assumedChildAge"]) == ("240.00", 11)
    compared = client.get("/api/compare", params={"ids": str(offer_id), "children": "1"})
    assert compared.status_code == 200, compared.text
    (item,) = compared.json()["data"]
    estimate = item["offer"]["departure"]["estimate"]
    assert (estimate["totalAmount"], estimate["assumedChildAge"]) == ("240.00", 11)


@pytest.mark.parametrize(
    "party",
    [
        {"children": "1", "childAges": "5"},  # oba načina odjednom
        {"children": "5"},  # najviše 4 deteta, kao uzrasta
        {"children": "-1"},
    ],
)
def test_neispravan_broj_dece_je_422(client: TestClient, party: dict[str, str]) -> None:
    response = client.get("/api/search", params={"destinationSlug": "hanioti", **party})
    assert response.status_code == 422, response.text
