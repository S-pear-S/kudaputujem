"""Pretraga po datumu sa "+/- 1 dan": polazak i dan ranije ili kasnije (ZADATAK 113, PORUKA 089)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from travelcore.enums import AccommodationKind, ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "soleazur-grcka"
_TODAY = date(2097, 1, 1)
_START = date(2097, 7, 10)


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.search.router import today_in_belgrade

    app.dependency_overrides[today_in_belgrade] = lambda: _TODAY
    client = TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})
    offer = OfferIn(
        source_slug=_SLUG,
        external_id="dan-ranije-hanioti",
        product_kind=ProductKind.PACKAGE,
        title="Vila Dan Ranije",
        url="https://soleazur.rs/ponuda",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name="Vila Dan Ranije", kind=AccommodationKind.VILLA),
        transport_type=TransportType.BUS,
        departures=[
            DepartureIn(
                start_date=_START,
                end_date=_START + timedelta(days=10),
                transport_type=TransportType.BUS,
                prices=[
                    PriceIn(
                        room_code="1/2+1", capacity_adults=2, capacity_extra=1, amount=Decimal(100)
                    )
                ],
            )
        ],
    )
    run_id = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text
    yield client
    app.dependency_overrides.clear()


def _found(client: TestClient, **params: str) -> list[str]:
    response = client.get("/api/search", params={"destinationSlug": "hanioti", **params})
    assert response.status_code == 200, response.text
    return [card["departure"]["startDate"] for card in response.json()["data"]]


@pytest.mark.parametrize("party", [{}, {"children": "1"}])
@pytest.mark.parametrize(
    ("date_from", "date_to"),
    [
        ("2097-07-11", "2097-07-11"),  # polazak je dan ranije
        ("2097-07-09", "2097-07-09"),  # polazak je dan kasnije
        ("2097-07-11", None),  # samo "od"
        (None, "2097-07-09"),  # samo "do"
    ],
)
def test_polazak_dan_ranije_ili_kasnije(
    client: TestClient, party: dict[str, str], date_from: str | None, date_to: str | None
) -> None:
    dates = {
        **({"dateFrom": date_from} if date_from else {}),
        **({"dateTo": date_to} if date_to else {}),
        **party,
    }
    assert _found(client, **dates) == []
    assert _found(client, **dates, flexibleDates="true") == ["2097-07-10"]


def test_dva_dana_razlike_nisu_u_opsegu(client: TestClient) -> None:
    window = {"dateFrom": "2097-07-12", "dateTo": "2097-07-14", "flexibleDates": "true"}
    assert _found(client, **window) == []
    window = {"dateFrom": "2097-07-06", "dateTo": "2097-07-08", "flexibleDates": "true"}
    assert _found(client, **window) == []


def test_bez_datuma_opcija_nema_smisla(client: TestClient) -> None:
    response = client.get(
        "/api/search", params={"destinationSlug": "hanioti", "flexibleDates": "true"}
    )
    assert response.status_code == 422, response.text
    assert "flexibleDates" in response.text


@pytest.mark.parametrize("party", [{}, {"children": "1"}])
@pytest.mark.parametrize(
    "dates",
    [
        {"dateFrom": "0001-01-01"},
        {"dateTo": "9999-12-31"},
        {"dateFrom": "0001-01-01", "dateTo": "9999-12-31"},
        {"dateFrom": "0001-01-01", "dateTo": "0001-01-01"},
        {"dateFrom": "9999-12-31", "dateTo": "9999-12-31"},
    ],
)
def test_krajnji_datumi_se_ne_pomeraju_preko_granice(
    client: TestClient, party: dict[str, str], dates: dict[str, str]
) -> None:
    """Dan pre 0001-01-01 i dan posle 9999-12-31 ne postoje: opseg staje na granici, a ruta
    odgovara kao i bez "+/- 1 dan", a ne 500 (ZADATAK 121)."""
    expected = _found(client, **dates, **party)
    assert _found(client, **dates, **party, flexibleDates="true") == expected
