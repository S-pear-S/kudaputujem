"""Isti smeštaj kod drugih agencija, u `GET /api/offers/{id}` (funkcije-v1, B1 do B3).

Sačuvane stranice Sole Azura i Oktopoda nemaju nijedan zajednički smeštaj, pa su ponude ovde
izmišljene. Ime ima dve reči, jer se hotel sa imenom od jedne ne spaja sam (ADR 0007).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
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

_MINE = "soleazur-grcka"
_OTHER = "oktopod-grcka"
_JULY = date(2097, 7, 1)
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


def _departure(
    start: date = _JULY, price: int | None = 100, *, nights: int = 10, **fields: Any
) -> DepartureIn:
    currency = fields.pop("currency", "EUR")
    prices = (
        []
        if price is None
        else [PriceIn(room_code="1/2", amount=Decimal(price), currency=currency)]
    )
    values: dict[str, Any] = {
        "start_date": start,
        "end_date": start + timedelta(days=nights),
        "transport_type": TransportType.BUS,
        "prices": prices,
    }
    return DepartureIn(**{**values, **fields})


def _ingest(
    client: TestClient, slug: str, title: str, *departures: DepartureIn, **fields: Any
) -> int:
    """Upisuje ponudu i vraća njen `id`."""
    values: dict[str, Any] = {
        "product_kind": ProductKind.PACKAGE,
        "accommodation": AccommodationIn(name="Vila Plava Laguna"),
        "board_type": BoardType.BB,
    }
    offer = OfferIn(
        source_slug=slug,
        external_id=f"isti-{title}",
        title=title,
        url=f"https://{slug.split('-')[0]}.rs/{title.lower()}",
        destination_raw="Hanioti",
        transport_type=TransportType.BUS,
        departures=list(departures),
        **{**values, **fields},
    )
    run_id = client.post("/internal/runs", json={"source_slug": slug}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=slug, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text
    offer_id: int = _execute("SELECT id FROM offer WHERE title = %(t)s", t=title)[0]["id"]
    return offer_id


def _execute(query: str, **args: Any) -> list[dict[str, Any]]:
    """Priprema testa radi pod vlasnikom baze: API nema sva ova prava."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query, args)
        return cursor.fetchall() if cursor.description else []


def _same(client: TestClient, offer_id: int, **params: Any) -> Any:
    response = client.get(f"/api/offers/{offer_id}", params=params)
    assert response.status_code == 200, response.text
    return response.json()["sameAccommodation"]


def _titles(same: dict[str, Any]) -> list[str]:
    return [other["title"] for other in same["offers"]]


def test_ponuda_druge_agencije_sa_razlikom_u_ceni(client: TestClient) -> None:
    mine = _ingest(client, _MINE, "Moja", _departure(price=100))
    other = _ingest(
        client,
        _OTHER,
        "Druga",
        _departure(
            price=85,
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
        board_type=BoardType.HB,
    )
    same = _same(client, mine)
    (departure,) = client.get(f"/api/offers/{mine}").json()["departures"]
    assert same["departureId"] == departure["departureId"]
    (found,) = same["offers"]
    assert (found["offerId"], found["slug"]) == (other, "druga")
    assert found["url"] == "https://oktopod.rs/druga"
    assert found["agency"]["slug"] == "oktopod-travel"
    assert found["lastSeenAt"]
    assert found["departure"]["startDate"] == "2097-07-01"
    assert found["departure"]["boardType"] == "HB"
    assert found["transportIncluded"] is True
    assert found["price"] == {
        "totalAmount": "172.00",
        "perPersonAmount": "86.00",
        "currency": "EUR",
        "agencyTotalAmount": "172.00",
        "agencyCurrency": "EUR",
        "adults": 2,
        "childAges": [],
        "childPricing": None,
        "childAgeOn": None,
        "assumedChildAge": None,
        "baseAmount": "170.00",
        "surchargeItems": [
            {
                "name": "Taksa",
                "unit": "PER_PERSON",
                "payable": "IN_ADVANCE",
                "amount": "2.00",
                "agencyAmount": "2.00",
                "agencyCurrency": "EUR",
            }
        ],
        "unknownSurcharges": [],
        "inAdvanceAmount": "172.00",
        "onSiteAmount": "0.00",
        "notStatedAmount": "0.00",
    }
    assert found["priceDifference"] == "-28.00"

    # Isti broj odraslih sa obe strane, i obrnut znak iz ugla druge agencije.
    assert _same(client, mine, adults=4)["offers"][0]["priceDifference"] == "-56.00"
    assert _same(client, other)["offers"][0]["priceDifference"] == "28.00"


def test_bira_se_isti_pa_najblizi_termin(client: TestClient) -> None:
    mine = _ingest(client, _MINE, "Moja", _departure())
    week = timedelta(days=7)
    _ingest(
        client,
        _OTHER,
        "Druga",
        _departure(_JULY - 3 * week, 10),
        _departure(_JULY + week, 90),
        _departure(_JULY, 95, nights=7),
        _departure(_JULY, 99),
    )

    def nearest() -> tuple[str, int]:
        (found,) = _same(client, mine)["offers"]
        return found["departure"]["startDate"], found["departure"]["nights"]

    assert nearest() == ("2097-07-01", 10)
    _execute("UPDATE departure SET gone_at = now() WHERE start_date = '2097-07-01' AND nights = 10"
             " AND offer_id = (SELECT id FROM offer WHERE title = 'Druga')")
    assert nearest() == ("2097-07-01", 7)
    _execute("UPDATE departure SET gone_at = now() WHERE nights = 7")
    assert nearest() == ("2097-07-08", 10)


def test_poredi_se_prvi_aktivan_termin(client: TestClient) -> None:
    second = _JULY + timedelta(days=10)
    mine = _ingest(
        client, _MINE, "Moja", _departure(is_available=False), _departure(second, 200)
    )
    _ingest(client, _OTHER, "Druga", _departure(price=90), _departure(second, 150))
    (found,) = _same(client, mine)["offers"]
    assert (found["departure"]["startDate"], found["priceDifference"]) == (
        "2097-07-11",
        "-100.00",
    )


def test_poredi_se_izabrani_termin(client: TestClient) -> None:
    second = _JULY + timedelta(days=10)
    mine = _ingest(client, _MINE, "Moja", _departure(), _departure(second, 200))
    other = _ingest(client, _OTHER, "Druga", _departure(price=90), _departure(second, 150))
    first_id, second_id = (
        d["departureId"] for d in client.get(f"/api/offers/{mine}").json()["departures"]
    )
    foreign_id = client.get(f"/api/offers/{other}").json()["departures"][1]["departureId"]

    def compared(**params: Any) -> tuple[int, str, str]:
        same = _same(client, mine, **params)
        (found,) = same["offers"]
        return same["departureId"], found["departure"]["startDate"], found["priceDifference"]

    assert compared(departureId=second_id) == (second_id, "2097-07-11", "-100.00")
    assert compared(departureId=first_id) == (first_id, "2097-07-01", "-20.00")
    # Termin koji ova ponuda nema, ili ga više nema: prvi aktivan, kao bez parametra.
    assert compared(departureId=foreign_id) == compared()
    assert compared()[0] == first_id


def test_neispravan_izabrani_termin(client: TestClient) -> None:
    for value in ("0", "x", str(2**63)):
        assert client.get("/api/offers/1", params={"departureId": value}).status_code == 422


def test_uz_isteklu_ponudu_nema_razlike(client: TestClient) -> None:
    """Druge ponude su tada najkorisnije, ali sa poslednjom poznatom cenom se ne poredi."""
    mine = _ingest(client, _MINE, "Moja", _departure(is_available=False))
    _ingest(client, _OTHER, "Druga", _departure(price=90))
    (found,) = _same(client, mine)["offers"]
    assert (found["price"]["totalAmount"], found["priceDifference"]) == ("180.00", None)


def test_druga_valuta_nema_razliku(client: TestClient) -> None:
    mine = _ingest(client, _MINE, "Moja", _departure())
    _ingest(client, _OTHER, "Druga", _departure(price=11000, currency="RSD"))
    (found,) = _same(client, mine)["offers"]
    price = found["price"]
    assert (price["agencyCurrency"], price["currency"], found["priceDifference"]) == (
        "RSD",
        "EUR",
        None,
    )


def test_razlika_u_dinarima_je_razlika_prikazanih_iznosa(client: TestClient) -> None:
    mine = _ingest(client, _MINE, "Moja", _departure(price=100))
    _ingest(client, _OTHER, "Druga", _departure(price=85))
    detail = client.get(f"/api/offers/{mine}", params={"currency": "RSD"}).json()
    rate = Decimal(detail["exchangeRate"]["eurRsd"])
    (found,) = detail["sameAccommodation"]["offers"]
    other = (Decimal("170.00") * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    own = (Decimal("200.00") * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    assert (found["price"]["totalAmount"], found["price"]["currency"]) == (str(other), "RSD")
    assert (found["price"]["agencyTotalAmount"], found["price"]["agencyCurrency"]) == (
        "170.00",
        "EUR",
    )
    assert found["priceDifference"] == str(other - own)
    (departure,) = detail["departures"]
    assert departure["estimate"]["totalAmount"] == str(own)


def test_bez_cene_je_na_kraju_i_bez_izmisljene_cene(client: TestClient) -> None:
    mine = _ingest(client, _MINE, "Moja", _departure())
    _ingest(client, _OTHER, "Bez cene", _departure(price=None))
    _ingest(client, _OTHER, "Dalja", _departure(_JULY + timedelta(days=5), 70))
    _ingest(client, _OTHER, "Skuplja", _departure(price=90))
    _ingest(client, _OTHER, "Jeftinija", _departure(price=80))
    same = _same(client, mine)
    # Prvo isti termin, po ceni.
    assert _titles(same) == ["Jeftinija", "Skuplja", "Dalja", "Bez cene"]
    assert (same["offers"][3]["price"], same["offers"][3]["priceDifference"]) == (None, None)


def test_termin_sa_cenom_ima_prednost_nad_blizim_bez_cene(client: TestClient) -> None:
    mine = _ingest(client, _MINE, "Moja", _departure())
    _ingest(
        client,
        _OTHER,
        "Druga",
        _departure(price=None),
        _departure(_JULY + timedelta(days=10), 90),
    )
    (found,) = _same(client, mine)["offers"]
    assert found["departure"]["startDate"] == "2097-07-11"


def test_sta_ne_izlazi(client: TestClient) -> None:
    mine = _ingest(client, _MINE, "Moja", _departure())
    _ingest(client, _MINE, "Ista agencija", _departure())
    _ingest(
        client,
        _OTHER,
        "Drugi hotel",
        _departure(),
        accommodation=AccommodationIn(name="Vila Crvena Laguna"),
    )
    _ingest(client, _OTHER, "Samo prevoz", _departure(), product_kind=ProductKind.TRANSPORT)
    _ingest(client, _OTHER, "Popunjena", _departure(is_available=False))
    _ingest(client, _OTHER, "Nestala", _departure())
    _execute("UPDATE offer SET is_active = FALSE WHERE title = 'Nestala'")
    _ingest(client, _OTHER, "Stara", _departure())
    _execute("UPDATE offer SET last_seen_at = now() - interval '97 hours' WHERE title = 'Stara'")
    assert _same(client, mine)["offers"] == []


def test_prosao_termin_druge_agencije_ne_izlazi(client: TestClient) -> None:
    mine = _ingest(client, _MINE, "Moja", _departure(_JULY + timedelta(days=3)))
    _ingest(client, _OTHER, "Druga", _departure())
    assert len(_same(client, mine)["offers"]) == 1
    _today["value"] = _JULY + timedelta(days=1)
    assert _same(client, mine)["offers"] == []


@pytest.mark.parametrize("table", ["source", "agency"])
def test_iskljucen_izvor_ili_agencija_ne_izlazi(client: TestClient, table: str) -> None:
    mine = _ingest(client, _MINE, "Moja", _departure())
    _ingest(client, _OTHER, "Druga", _departure())
    column = {"source": "is_enabled", "agency": "is_active"}[table]
    switch = (
        f"UPDATE {table} SET {column} = %(on)s"
        f" WHERE id = (SELECT {table}_id FROM offer WHERE title = 'Druga')"
    )
    try:
        _execute(switch, on=False)
        assert _same(client, mine)["offers"] == []
    finally:
        _execute(switch, on=True)


def test_bez_smestaja_ili_termina_nema_poredjenja(client: TestClient) -> None:
    bus = _ingest(
        client,
        _MINE,
        "Autobus",
        _departure(),
        product_kind=ProductKind.TRANSPORT,
        accommodation=None,
    )
    assert _same(client, bus) is None
    mine = _ingest(client, _MINE, "Moja", _departure())
    _execute("UPDATE offer SET is_active = FALSE WHERE title = 'Moja'")
    assert _same(client, mine) is None


def _bus(client: TestClient, slug: str, title: str, start: date, *, price: int = 60) -> int:
    """Ponuda samo prevoza: sedište se upisuje sa kapacitetom 1 (search-v1, odeljak 8)."""
    seat = PriceIn(room_code="sedište", capacity_adults=1, amount=Decimal(price))
    return _ingest(
        client,
        slug,
        title,
        _departure(start, None, nights=10, departure_place_raw="Beograd", prices=[seat]),
        product_kind=ProductKind.TRANSPORT,
        accommodation=None,
    )


def _options(client: TestClient, offer_id: int, **params: Any) -> list[list[str]]:
    response = client.get(f"/api/offers/{offer_id}", params=params)
    assert response.status_code == 200, response.text
    return [
        [option["title"] for option in departure["transportOptions"]]
        for departure in response.json()["departures"]
    ]


def test_uz_termin_bez_prevoza_je_prevoz_drugih_agencija(client: TestClient) -> None:
    mine = _ingest(
        client,
        _MINE,
        "Samo smestaj",
        _departure(_JULY),
        _departure(_JULY + timedelta(days=20)),
        product_kind=ProductKind.ACCOMMODATION,
    )
    bus = _bus(client, _OTHER, "Autobus", _JULY - timedelta(days=1))
    _bus(client, _OTHER, "Kasni autobus", _JULY + timedelta(days=11))
    _bus(client, _MINE, "Autobus iste agencije", _JULY)

    response = client.get(f"/api/offers/{mine}", params={"adults": 3})
    first, later = response.json()["departures"]
    (option,) = first["transportOptions"]
    assert option["offerId"] == bus
    assert option["agency"]["slug"] == "oktopod-travel"
    assert option["url"] == "https://oktopod.rs/autobus"
    assert option["departure"]["startDate"] == "2097-06-30"
    assert option["departure"]["departurePlaceRaw"] == "Beograd"
    # Sedište po odraslom, bez zbira sa smeštajem: svaki deo se kupuje posebno.
    assert option["price"]["totalAmount"] == "180.00"
    assert option["price"]["adults"] == 3
    assert later["transportOptions"] == []


def test_uz_termin_sa_prevozom_ili_neaktivan_nema_ponuda_prevoza(client: TestClient) -> None:
    package = _ingest(client, _MINE, "Aranzman", _departure(_JULY))
    alone = _ingest(
        client, _MINE, "Samo smestaj", _departure(_JULY), product_kind=ProductKind.ACCOMMODATION
    )
    _bus(client, _OTHER, "Autobus", _JULY)
    assert _options(client, package) == [[]]
    assert _options(client, alone) == [["Autobus"]]
    # Popunjen termin se još prikazuje, ali se uz njega ništa ne nudi.
    _execute("UPDATE departure SET sold_out_at = now() WHERE offer_id = %(id)s", id=alone)
    assert _options(client, alone) == [[]]
