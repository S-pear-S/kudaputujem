"""`GET /api/offers/{id}`: detalji jedne ponude i stanja termina (funkcije-v1, A1 i A3)."""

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
    PriceSlot,
    PricingBasis,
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
_FIRST = date(2097, 7, 1)
_SECOND = date(2097, 7, 11)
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


def _departure(start: date, **fields: Any) -> DepartureIn:
    values: dict[str, Any] = {
        "start_date": start,
        "end_date": start + timedelta(days=10),
        "transport_type": TransportType.BUS,
        "departure_place_raw": "Niš",
        "prices": [PriceIn(room_code="1/2", room_name="Dvokrevetna", amount=Decimal("100"))],
    }
    return DepartureIn(**{**values, **fields})


def _ingest(client: TestClient, *departures: DepartureIn, **fields: Any) -> int:
    """Upisuje ponudu i vraća njen `id`."""
    offer = OfferIn(
        source_slug=_SLUG,
        external_id="detalji-1",
        product_kind=ProductKind.PACKAGE,
        title="Probni detalji, Hanioti",
        url="https://soleazur.rs/detalji/1",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name="Vila Probnih Detalja", stars=3),
        transport_type=TransportType.BUS,
        board_type=BoardType.BB,
        departures=list(departures),
        **fields,
    )
    run_id = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text
    offer_id: int = _execute("SELECT id FROM offer WHERE external_id = 'detalji-1'")[0]["id"]
    return offer_id


def _execute(query: str, **args: Any) -> list[dict[str, Any]]:
    """Priprema testa radi pod vlasnikom baze: API nema sva ova prava."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query, args)
        return cursor.fetchall() if cursor.description else []


def _get(client: TestClient, offer_id: int, **params: Any) -> dict[str, Any]:
    response = client.get(f"/api/offers/{offer_id}", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _states(body: dict[str, Any]) -> list[tuple[str, str]]:
    return [(d["startDate"], d["state"]) for d in body["departures"]]


def _age(start: date, column: str, days: int) -> None:
    assert column in ("gone_at", "sold_out_at")
    _execute(
        f"UPDATE departure SET {column} = now() - make_interval(days => %(days)s, mins => 5)"
        " WHERE start_date = %(start)s",
        days=days,
        start=start,
    )


# --------------------------------------------------------------------------- sadržaj


def test_sve_sto_agencija_prikazuje(client: TestClient) -> None:
    prices = [
        PriceIn(
            room_code="1/2+1",
            room_name="Studio",
            capacity_adults=2,
            capacity_extra=1,
            amount=Decimal("199.90"),
            original_amount=Decimal("249.90"),
            discount_label="first minute",
        ),
        PriceIn(
            room_code="1/2+1",
            capacity_adults=2,
            capacity_extra=1,
            slot=PriceSlot.CHILD,
            child_age_from=2,
            child_age_to=11,
            amount=Decimal("0"),
        ),
        PriceIn(
            room_code="A4",
            capacity_total=4,
            slot=PriceSlot.UNIT,
            pricing_basis=PricingBasis.PER_UNIT_PER_NIGHT,
            board_type=BoardType.RO,
            min_stay_nights=7,
            amount=Decimal("60"),
        ),
    ]
    offer_id = _ingest(
        client,
        _departure(
            _FIRST,
            prices=prices,
            surcharges=[
                SurchargeIn(
                    name="Taksa",
                    kind=SurchargeKind.MANDATORY,
                    unit=SurchargeUnit.PER_PERSON,
                    amount=Decimal("1.5"),
                    payable=Payable.ON_SITE,
                )
            ],
        ),
        included=["Prevoz autobusom"],
        not_included=["Osiguranje"],
        surcharges=[
            SurchargeIn(
                name="Izlet",
                kind=SurchargeKind.OPTIONAL,
                unit=SurchargeUnit.PER_BOOKING,
                payable=Payable.IN_ADVANCE,
            )
        ],
    )
    body = _get(client, offer_id)
    departure = body["departures"][0]

    assert (body["offerId"], body["title"]) == (offer_id, "Probni detalji, Hanioti")
    assert body["slug"] == "probni-detalji-hanioti"
    assert body["url"] == "https://soleazur.rs/detalji/1"
    assert body["state"] == "ACTIVE"
    assert body["agency"]["name"]
    assert body["accommodation"] == {"name": "Vila Probnih Detalja", "stars": 3.0}
    assert body["destination"]["slug"] == "hanioti"
    assert (body["included"], body["notIncluded"]) == (["Prevoz autobusom"], ["Osiguranje"])
    assert (body["description"], body["highlights"]) == (None, [])
    assert "images" not in body  # slike izvora se ne prikazuju (verdikt V7)

    assert {k: departure[k] for k in ("startDate", "endDate", "nights", "transportType")} == {
        "startDate": "2097-07-01",
        "endDate": "2097-07-11",
        "nights": 10,
        "transportType": "BUS",
    }
    assert (departure["departurePlaceRaw"], departure["boardType"]) == ("Niš", "BB")
    adult, child, unit = departure["prices"]
    assert adult == {
        "roomCode": "1/2+1",
        "roomName": "Studio",
        "capacityAdults": 2,
        "capacityExtra": 1,
        "slot": "ADULT",
        "pricingBasis": "PER_PERSON_PER_STAY",
        "boardType": None,
        "childAgeFrom": None,
        "childAgeTo": None,
        "amount": "199.90",
        "currency": "EUR",
        "originalAmount": "249.90",
        "discountLabel": "first minute",
        "minStayNights": None,
        "minPaying": None,
        "notes": None,
    }
    assert (child["slot"], child["childAgeFrom"], child["childAgeTo"]) == ("CHILD", 2, 11)
    assert child["amount"] == "0.00"
    assert (unit["slot"], unit["pricingBasis"]) == ("UNIT", "PER_UNIT_PER_NIGHT")
    assert (unit["boardType"], unit["minStayNights"]) == ("RO", 7)
    assert departure["surcharges"] == [
        {
            "name": "Taksa",
            "kind": "MANDATORY",
            "unit": "PER_PERSON",
            "amount": "1.50",
            "currency": "EUR",
            "payable": "ON_SITE",
        }
    ]
    # Doplata bez iznosa ostaje bez iznosa, ne postaje nula.
    (excursion,) = body["surcharges"]
    assert (excursion["name"], excursion["kind"]) == ("Izlet", "OPTIONAL")
    assert excursion["amount"] is None


def test_procena_je_ista_kao_u_pretrazi(client: TestClient) -> None:
    offer_id = _ingest(
        client,
        _departure(
            _FIRST,
            surcharges=[
                SurchargeIn(
                    name="Taksa",
                    kind=SurchargeKind.MANDATORY,
                    unit=SurchargeUnit.PER_PERSON,
                    amount=Decimal("1"),
                    payable=Payable.IN_ADVANCE,
                )
            ],
        ),
        _departure(_SECOND, prices=[]),
    )
    params = {"destinationSlug": "hanioti", "dateFrom": "2097-01-01", "dateTo": "2097-12-31"}
    for adults, total in ((2, "202.00"), (4, "404.00")):
        response = client.get("/api/search", params={**params, "adults": adults})
        (card,) = response.json()["data"]
        assert card["slug"] == "probni-detalji-hanioti"
        first, second = _get(client, offer_id, adults=adults)["departures"]
        assert first["estimate"] == card["price"]
        assert first["estimate"]["totalAmount"] == total
        assert first["estimate"]["onSiteAmount"] == "0.00"
        assert [i["name"] for i in first["estimate"]["surchargeItems"]] == ["Taksa"]
        assert second["estimate"] is None  # termin bez cene ostaje vidljiv, bez izmišljene cene


# --------------------------------------------------------------------------- stanja


def test_nestao_termin_je_istekao_sedam_dana_sa_poslednjom_cenom(client: TestClient) -> None:
    offer_id = _ingest(client, _departure(_FIRST), _departure(_SECOND))
    _ingest(client, _departure(_SECOND))

    body = _get(client, offer_id)
    assert body["state"] == "ACTIVE"
    # Aktivni su prvi, iako je istekao termin raniji.
    assert _states(body) == [("2097-07-11", "ACTIVE"), ("2097-07-01", "EXPIRED")]
    assert body["departures"][1]["prices"][0]["amount"] == "100.00"
    assert body["departures"][1]["estimate"]["totalAmount"] == "200.00"

    _age(_FIRST, "gone_at", 6)
    assert len(_get(client, offer_id)["departures"]) == 2
    _age(_FIRST, "gone_at", 7)
    assert _states(_get(client, offer_id)) == [("2097-07-11", "ACTIVE")]


def test_popunjen_termin_stoji_trideset_dana(client: TestClient) -> None:
    offer_id = _ingest(client, _departure(_FIRST, is_available=False))
    body = _get(client, offer_id)
    assert (body["state"], _states(body)) == ("SOLD_OUT", [("2097-07-01", "SOLD_OUT")])

    # Popunjen pa sklonjen sa sajta je i dalje popunjen.
    _age(_FIRST, "sold_out_at", 29)
    _age(_FIRST, "gone_at", 20)
    assert _states(_get(client, offer_id)) == [("2097-07-01", "SOLD_OUT")]
    _age(_FIRST, "sold_out_at", 30)
    body = _get(client, offer_id)
    assert (body["state"], body["departures"]) == ("GONE", [])


def test_prosao_termin_je_istekao_sedam_dana(client: TestClient) -> None:
    offer_id = _ingest(client, _departure(_FIRST), _departure(_SECOND, is_available=False))
    _today["value"] = _FIRST
    assert _states(_get(client, offer_id))[0] == ("2097-07-01", "ACTIVE")
    _today["value"] = _SECOND - timedelta(days=3)
    assert _states(_get(client, offer_id)) == [
        ("2097-07-01", "EXPIRED"),
        ("2097-07-11", "SOLD_OUT"),
    ]
    _today["value"] = _SECOND + timedelta(days=7)
    body = _get(client, offer_id)
    assert (body["state"], _states(body)) == ("EXPIRED", [("2097-07-11", "EXPIRED")])
    _today["value"] = _SECOND + timedelta(days=8)
    assert _get(client, offer_id)["state"] == "GONE"


def test_sklonjen_termin_se_ne_vraca_kad_prodje(client: TestClient) -> None:
    """Nestao davno pre polaska: dan polaska mu ne sme dati novih sedam dana."""
    offer_id = _ingest(client, _departure(_FIRST))
    _age(_FIRST, "gone_at", 20)
    _today["value"] = _FIRST + timedelta(days=1)
    assert _get(client, offer_id)["departures"] == []


def test_posle_roka_nema_cena_ali_ima_odrediste(client: TestClient) -> None:
    offer_id = _ingest(client, _departure(_FIRST))
    _execute("UPDATE offer SET is_active = FALSE WHERE id = %(id)s", id=offer_id)
    _age(_FIRST, "gone_at", 8)
    body = _get(client, offer_id)
    assert (body["state"], body["departures"], body["surcharges"]) == ("GONE", [], [])
    assert body["destination"]["slug"] == "hanioti"


def test_davno_vidjena_ponuda_nema_cene_ni_tvrdnju_da_je_nestala(client: TestClient) -> None:
    """Krug je pao ili je SUSPECT: ne znamo da li je ponuda još na sajtu."""
    offer_id = _ingest(client, _departure(_FIRST))
    _execute(
        "UPDATE offer SET last_seen_at = now() - interval '97 hours' WHERE id = %(id)s",
        id=offer_id,
    )
    body = _get(client, offer_id)
    assert (body["state"], body["departures"]) == ("STALE", [])


@pytest.mark.parametrize("table", ["source", "agency"])
def test_iskljucen_izvor_ili_agencija_je_404(client: TestClient, table: str) -> None:
    offer_id = _ingest(client, _departure(_FIRST))
    column = {"source": "is_enabled", "agency": "is_active"}[table]
    switch = (
        f"UPDATE {table} SET {column} = %(on)s"
        f" WHERE id = (SELECT {table}_id FROM offer WHERE id = %(id)s)"
    )
    try:
        _execute(switch, on=False, id=offer_id)
        response = client.get(f"/api/offers/{offer_id}")
    finally:
        _execute(switch, on=True, id=offer_id)
    assert response.status_code == 404
    assert response.json()["code"] == "offer_not_found"


# --------------------------------------------------------------------------- ugovor


def test_nepoznata_ponuda_je_404(client: TestClient) -> None:
    response = client.get(f"/api/offers/{2**63 - 1}")
    assert (response.status_code, response.json()["code"]) == (404, "offer_not_found")


@pytest.mark.parametrize(
    "path",
    [
        "abc",
        "0",
        str(2**63),
        "1?adults=0",
        "1?adults=9",
        # Sastav ima ista pravila kao u pretrazi.
        "1?childAges=18",
        "1?childAges=-1",
        "1?childAges=1&childAges=2&childAges=3&childAges=4&childAges=5",
        "1?adults=1&rooms=2",
        "1?rooms=0",
    ],
)
def test_neispravan_ulaz_je_422(client: TestClient, path: str) -> None:
    response = client.get(f"/api/offers/{path}")
    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")


def test_odgovor_sme_da_se_kesira(client: TestClient) -> None:
    offer_id = _ingest(client, _departure(_FIRST))
    response = client.get(f"/api/offers/{offer_id}")
    assert response.headers["cache-control"] == "public, max-age=60"
    assert "Origin" in response.headers["vary"]
