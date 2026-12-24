"""Upis ne briše istoriju termina (`docs/design/funkcije-v1.md`, 1.1).

Termin koji nestane sa sajta dobija `gone_at` i izlazi iz pretrage, a kad se vrati, isti red
ponovo važi. Izmena jedne cene ne dira ostale termine.
"""

from __future__ import annotations

import os
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from travelcore.enums import (
    Payable,
    ProductKind,
    SurchargeCode,
    SurchargeKind,
    SurchargeUnit,
    TransportType,
)
from travelcore.models import (
    AccommodationIn,
    DepartureIn,
    IngestBatch,
    OfferIn,
    PriceIn,
    SurchargeIn,
    TransportLegIn,
)

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "soleazur-grcka"
_FIRST = date(2098, 7, 1)
_SECOND = date(2098, 7, 11)


@pytest.fixture
def client() -> TestClient:
    from travelapi.app import app
    from travelapi.config import settings

    # `force` traži i ADMIN ključ (bezbednost-v2 B2); ovi testovi rade kao operater.
    headers = {"X-Api-Key": settings.ingest_api_key, "X-Admin-Key": settings.admin_api_key}
    return TestClient(app, headers=headers)


def _departure(start: date, *, price: str = "100", **fields: Any) -> DepartureIn:
    return DepartureIn(
        start_date=start,
        end_date=start + timedelta(days=10),
        transport_type=TransportType.OWN,
        prices=[PriceIn(room_code="1/2", capacity_adults=2, amount=Decimal(price))],
        surcharges=[
            SurchargeIn(
                code=SurchargeCode.TOURIST_TAX,
                name="Taksa",
                kind=SurchargeKind.MANDATORY,
                unit=SurchargeUnit.PER_PERSON,
                amount=Decimal("1.5"),
                payable=Payable.IN_ADVANCE,
            )
        ],
        legs=[TransportLegIn(mode=TransportType.OWN, from_place_raw="Niš", to_place_raw="Hanioti")],
        **fields,
    )


def _offer(*departures: DepartureIn, number: int = 1) -> OfferIn:
    return OfferIn(
        source_slug=_SLUG,
        external_id=f"istorija-{number}",
        product_kind=ProductKind.PACKAGE,
        title=f"Istorija termina {number}",
        url=f"https://soleazur.rs/istorija/{number}",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name=f"Probna istorija {number}"),
        transport_type=TransportType.OWN,
        departures=list(departures),
    )


def _ingest(client: TestClient, *offers: OfferIn, run_id: int | None = None) -> dict[str, int]:
    if run_id is None:
        run_id = _start(client)
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=list(offers))
    response = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert response.status_code == 200, response.text
    result: dict[str, int] = response.json()
    return result


def _start(client: TestClient) -> int:
    run_id: int = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    return run_id


def _day(client: TestClient, *offers: OfferIn, **finish: Any) -> None:
    run_id = _start(client)
    _ingest(client, *offers, run_id=run_id)
    body = {"status": "OK", "items_found": len(offers), "force": True, **finish}
    assert client.post(f"/internal/runs/{run_id}/finish", json=body).status_code == 200


def _rows(number: int = 1) -> dict[date, dict[str, Any]]:
    from travelapi import db

    with db.transaction() as conn:
        rows = conn.execute(
            """
            SELECT d.*, (SELECT array_agg(p.id ORDER BY p.id) FROM price_option p
                         WHERE p.departure_id = d.id) AS price_ids,
                   (SELECT array_agg(x.id) FROM surcharge x WHERE x.departure_id = d.id)
                       AS surcharge_ids,
                   (SELECT array_agg(l.id) FROM transport_leg l WHERE l.departure_id = d.id)
                       AS leg_ids
            FROM departure d JOIN offer o ON o.id = d.offer_id
            WHERE o.external_id = %(id)s
            """,
            {"id": f"istorija-{number}"},
        ).fetchall()
    return {row["start_date"]: row for row in rows}


def _found(client: TestClient) -> dict[str, int]:
    """Aktivne ponude iz pretrage: prvi termin i broj termina po ponudi."""
    params = {"dateFrom": "2098-01-01", "dateTo": "2098-12-31", "adults": 2}
    response = client.get("/api/search", params=params)
    assert response.status_code == 200, response.text
    return {
        card["departure"]["startDate"]: card["matchingDepartures"]
        for card in response.json()["data"]
        if card["state"] == "ACTIVE"
    }


def test_missing_departure_is_marked_and_not_searchable(client: TestClient) -> None:
    _ingest(client, _offer(_departure(_FIRST), _departure(_SECOND)))
    before = _rows()
    assert _found(client) == {"2098-07-01": 2}

    _ingest(client, _offer(_departure(_SECOND)))
    after = _rows()

    assert set(after) == {_FIRST, _SECOND}
    assert after[_FIRST]["gone_at"] is not None
    assert after[_FIRST]["price_ids"] == before[_FIRST]["price_ids"]  # poslednja cena ostaje
    assert after[_SECOND]["gone_at"] is None
    assert _found(client) == {"2098-07-11": 1}


def test_gone_at_keeps_the_first_moment(client: TestClient) -> None:
    _ingest(client, _offer(_departure(_FIRST), _departure(_SECOND)))
    _ingest(client, _offer(_departure(_SECOND)))
    gone_at = _rows()[_FIRST]["gone_at"]

    _ingest(client, _offer(_departure(_SECOND, price="120")))
    _ingest(client, _offer(_departure(_SECOND, price="120")))

    assert gone_at is not None
    assert _rows()[_FIRST]["gone_at"] == gone_at


def test_returned_departure_is_the_same_row(client: TestClient) -> None:
    both = _offer(_departure(_FIRST), _departure(_SECOND))
    _ingest(client, both)
    first_id = _rows()[_FIRST]["id"]
    _ingest(client, _offer(_departure(_SECOND)))

    _ingest(client, both)

    assert _rows()[_FIRST]["id"] == first_id
    assert _rows()[_FIRST]["gone_at"] is None
    assert _found(client) == {"2098-07-01": 2}


def test_only_the_changed_departure_is_rewritten(client: TestClient) -> None:
    _ingest(client, _offer(_departure(_FIRST), _departure(_SECOND)))
    before = _rows()

    _ingest(client, _offer(_departure(_FIRST, price="90"), _departure(_SECOND)))
    after = _rows()

    assert after[_FIRST]["id"] == before[_FIRST]["id"]
    assert after[_FIRST]["price_ids"] != before[_FIRST]["price_ids"]
    for column in ("id", "price_ids", "surcharge_ids", "leg_ids", "updated_at"):
        assert after[_SECOND][column] == before[_SECOND][column], column
    for column in ("surcharge_ids", "leg_ids"):
        assert after[_FIRST][column] == before[_FIRST][column], column


def test_successful_run_marks_departures_of_a_missing_offer(client: TestClient) -> None:
    offers = _offer(_departure(_FIRST)), _offer(_departure(_FIRST), number=2)
    _day(client, *offers)
    _day(client, offers[1])
    assert _rows()[_FIRST]["gone_at"] is not None
    assert _rows(2)[_FIRST]["gone_at"] is None

    # Vraća se sa istim sadržajem, dakle kroz granu "nije se promenila".
    _day(client, *offers)
    assert _rows()[_FIRST]["gone_at"] is None


def test_unchanged_offer_does_not_revive_old_departures(client: TestClient) -> None:
    _ingest(client, _offer(_departure(_FIRST), _departure(_SECOND)))
    shorter = _offer(_departure(_SECOND))
    _ingest(client, shorter)

    assert _ingest(client, shorter)["unchanged"] == 1
    assert _rows()[_FIRST]["gone_at"] is not None
    assert _rows()[_FIRST]["last_seen_at"] < _rows()[_SECOND]["last_seen_at"]


def test_failed_run_or_page_marks_nothing(client: TestClient) -> None:
    offers = _offer(_departure(_FIRST)), _offer(_departure(_FIRST), number=2)
    _day(client, *offers)
    _day(client, offers[1], status="FAILED")
    _day(client, offers[1], failed_pages=[offers[0].url])
    assert _rows()[_FIRST]["gone_at"] is None


def test_sold_out_at_follows_availability(client: TestClient) -> None:
    _ingest(client, _offer(_departure(_FIRST, is_available=True)))
    assert _rows()[_FIRST]["sold_out_at"] is None

    _ingest(client, _offer(_departure(_FIRST, is_available=False)))
    sold_out_at = _rows()[_FIRST]["sold_out_at"]
    assert sold_out_at is not None
    assert _found(client) == {}

    _ingest(client, _offer(_departure(_FIRST, is_available=False, price="90")))
    assert _rows()[_FIRST]["sold_out_at"] == sold_out_at

    _ingest(client, _offer(_departure(_FIRST, is_available=True)))
    assert _rows()[_FIRST]["sold_out_at"] is None


def test_content_hash_behaves_as_before(client: TestClient) -> None:
    offer = _offer(_departure(_FIRST), _departure(_SECOND))
    assert _ingest(client, offer)["created"] == 1
    assert _ingest(client, offer)["unchanged"] == 1
    assert _ingest(client, _offer(_departure(_FIRST)))["updated"] == 1
    assert _ingest(client, offer)["updated"] == 1


def test_two_equal_departures_are_rejected_not_merged(client: TestClient) -> None:
    result = _ingest(client, _offer(_departure(_FIRST), _departure(_FIRST, price="50")))
    assert result["failed"] == 1
    assert _rows() == {}


def test_offer_summary_counts_only_current_departures(client: TestClient) -> None:
    from travelapi import db

    _ingest(client, _offer(_departure(_FIRST), _departure(_SECOND)))
    _ingest(client, _offer(_departure(_SECOND)))
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT first_departure, departure_count FROM offer WHERE external_id = 'istorija-1'"
        ).fetchone()
    assert row == {"first_departure": _SECOND, "departure_count": 1}
