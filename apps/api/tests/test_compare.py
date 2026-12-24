"""`GET /api/compare`: do četiri ponude jedna pored druge (funkcije-v1, B4)."""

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
    BoardType,
    Payable,
    ProductKind,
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
)

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "soleazur-grcka"
_JULY = date(2097, 7, 1)
_AUGUST = date(2097, 8, 1)
_today = {"value": date(2097, 1, 1)}


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.search.router import today_in_belgrade

    _today["value"] = date(2097, 1, 1)
    app.dependency_overrides[today_in_belgrade] = lambda: _today["value"]
    yield TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})
    app.dependency_overrides.clear()


def _departure(start: date, price: str = "100", **fields: Any) -> DepartureIn:
    values: dict[str, Any] = {
        "start_date": start,
        "end_date": start + timedelta(days=10),
        "transport_type": TransportType.BUS,
        "prices": [PriceIn(room_code="1/2", room_name="Dvokrevetna", amount=Decimal(price))],
    }
    return DepartureIn(**{**values, **fields})


def _ingest(client: TestClient, title: str, *departures: DepartureIn, **fields: Any) -> int:
    """Upisuje ponudu i vraća njen `id`."""
    offer = OfferIn(
        source_slug=_SLUG,
        external_id=f"poredi-{title}",
        product_kind=ProductKind.PACKAGE,
        title=title,
        url=f"https://soleazur.rs/{title.lower()}",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name=f"Vila Probna {title}"),
        transport_type=TransportType.BUS,
        board_type=BoardType.BB,
        departures=list(departures),
        **fields,
    )
    run_id = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text
    offer_id: int = _execute("SELECT id FROM offer WHERE title = %(t)s", t=title)[0]["id"]
    return offer_id


def _execute(query: str, **args: Any) -> list[dict[str, Any]]:
    """Priprema testa radi pod vlasnikom baze: API nema sva ova prava."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query, args)
        return cursor.fetchall() if cursor.description else []


def _departure_id(offer_id: int, start: date) -> int:
    (row,) = _execute(
        "SELECT id FROM departure WHERE offer_id = %(o)s AND start_date = %(s)s",
        o=offer_id,
        s=start,
    )
    departure_id: int = row["id"]
    return departure_id


def _compare(client: TestClient, *ids: object, **params: Any) -> list[dict[str, Any]]:
    response = client.get("/api/compare", params={"ids": ",".join(map(str, ids)), **params})
    assert response.status_code == 200, response.text
    data: list[dict[str, Any]] = response.json()["data"]
    return data


def test_cetiri_ponude_trazenim_redom(client: TestClient) -> None:
    ids = [
        _ingest(client, title, _departure(_JULY)) for title in ("Prva", "Druga", "Treca", "Cetvrta")
    ]
    ids.reverse()
    assert [item["offer"]["title"] for item in _compare(client, *ids)] == [
        "Cetvrta",
        "Treca",
        "Druga",
        "Prva",
    ]


def test_izabrani_termin_sa_istom_cenom_kao_na_detaljima(client: TestClient) -> None:
    offer_id = _ingest(
        client,
        "Prva",
        _departure(_JULY),
        _departure(
            _AUGUST,
            "150.50",
            surcharges=[
                SurchargeIn(
                    name="Taksa",
                    kind=SurchargeKind.MANDATORY,
                    unit=SurchargeUnit.PER_PERSON,
                    payable=Payable.IN_ADVANCE,
                )
            ],
        ),
        surcharges=[
            SurchargeIn(
                name="Osiguranje",
                kind=SurchargeKind.OPTIONAL,
                unit=SurchargeUnit.PER_PERSON,
                payable=Payable.IN_ADVANCE,
            )
        ],
    )
    chosen = _departure_id(offer_id, _AUGUST)
    (item,) = _compare(client, f"{offer_id}-{chosen}", adults=4)
    assert (item["offerId"], item["departureId"]) == (offer_id, chosen)

    detail = client.get(f"/api/offers/{offer_id}", params={"adults": 4}).json()
    (shown,) = (d for d in detail["departures"] if d["departureId"] == chosen)
    departure = item["offer"]["departure"]
    # Cene po sobama, cena po noćenju i prevoz drugih agencija su samo na detaljima.
    only_detail = {"prices", "perNightAmount", "transportOptions"}
    assert departure == {key: value for key, value in shown.items() if key not in only_detail}
    estimate = departure["estimate"]
    assert (estimate["totalAmount"], estimate["perPersonAmount"]) == ("602.00", "150.50")
    assert estimate["rooms"] == [{"roomCode": "1/2", "roomName": "Dvokrevetna", "count": 2}]
    assert [s["name"] for s in departure["surcharges"]] == ["Taksa"]
    assert [s["name"] for s in item["offer"]["surcharges"]] == ["Osiguranje"]


def test_bez_termina_se_uzima_prvi_aktivan(client: TestClient) -> None:
    offer_id = _ingest(client, "Prva", _departure(_JULY), _departure(_AUGUST))
    (item,) = _compare(client, offer_id)
    assert item["departureId"] is None
    assert item["offer"]["departure"]["startDate"] == _JULY.isoformat()


def test_nestao_termin_se_ne_zamenjuje_drugim(client: TestClient) -> None:
    """Cena drugog termina pod izborom posetioca bila bi pogrešna cena."""
    offer_id = _ingest(
        client,
        "Prva",
        _departure(_JULY),
        surcharges=[
            SurchargeIn(
                name="Taksa",
                kind=SurchargeKind.MANDATORY,
                unit=SurchargeUnit.PER_PERSON,
                payable=Payable.IN_ADVANCE,
            )
        ],
    )
    foreign = _ingest(client, "Druga", _departure(_AUGUST))
    for departure_id in (2**62, _departure_id(foreign, _AUGUST)):
        (item,) = _compare(client, f"{offer_id}-{departure_id}")
        offer = item["offer"]
        assert (offer["state"], offer["departure"], offer["surcharges"]) == ("ACTIVE", None, [])


def test_istekla_ostaje_sa_oznakom_a_nepoznata_bez_ponude(client: TestClient) -> None:
    offer_id = _ingest(client, "Prva", _departure(_JULY))
    _today["value"] = _JULY + timedelta(days=1)
    expired, unknown = _compare(client, offer_id, 2**62)
    assert expired["offer"]["departure"]["state"] == "EXPIRED"
    assert unknown == {"offerId": 2**62, "departureId": None, "offer": None}


def test_iskljucen_izvor_nestaje_iz_poredjenja(client: TestClient) -> None:
    offer_id = _ingest(client, "Prva", _departure(_JULY))
    switch = "UPDATE source SET is_enabled = %(on)s WHERE slug = %(slug)s"
    try:
        _execute(switch, on=False, slug=_SLUG)
        (item,) = _compare(client, offer_id)
    finally:
        _execute(switch, on=True, slug=_SLUG)
    assert item["offer"] is None


@pytest.mark.parametrize(
    "query",
    [
        "",
        "ids=",
        "ids=1,2,3,4,5",
        "ids=0",
        "ids=1,",
        "ids=abc",
        "ids=1-",
        "ids=1-2-3",
        f"ids={2**63}",
        f"ids=1-{2**63}",
        "ids=1&adults=9",
        "ids=1&childAges=18",
        "ids=1&adults=2&rooms=3",
    ],
)
def test_neispravan_ulaz_je_422(client: TestClient, query: str) -> None:
    response = client.get(f"/api/compare?{query}")
    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
