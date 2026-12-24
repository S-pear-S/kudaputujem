"""Ista ponuda ima isti ukupan iznos, sa obaveznim doplatama, na svakom mestu (ZADATAK 145)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from travelcore.enums import (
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

_MINE, _OTHER = "soleazur-grcka", "oktopod-grcka"
_JULY = date(2097, 7, 1)
_U = SurchargeUnit

#: Sastavi: dvoje iz indeksa, isto dvoje kroz solver, i dvoje sa detetom.
_PARTIES: list[dict[str, Any]] = [
    {"adults": 2},
    {"adults": 2, "rooms": 1},
    {"adults": 2, "childAges": 5},
]


def _travellers(party: dict[str, Any]) -> int:
    return 3 if "childAges" in party else int(party["adults"])


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.search.router import today_in_belgrade

    with psycopg.connect(DATABASE_URL or "") as conn:
        conn.execute(
            "INSERT INTO exchange_rate (rate_date, currency, rate_rsd)"
            " VALUES ('2026-12-18', 'USD', 100.123456)"
        )
    app.dependency_overrides[today_in_belgrade] = lambda: date(2097, 1, 1)
    yield TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})
    app.dependency_overrides.clear()
    with psycopg.connect(DATABASE_URL or "") as conn:
        conn.execute("DELETE FROM exchange_rate")


def _tax(name: str, amount: str | None, unit: SurchargeUnit, **changes: Any) -> SurchargeIn:
    values: dict[str, Any] = {
        "kind": SurchargeKind.MANDATORY,
        "payable": Payable.IN_ADVANCE,
        "amount": None if amount is None else Decimal(amount),
        "currency": None if amount is None else "EUR",
    }
    return SurchargeIn(name=name, unit=unit, **{**values, **changes})


#: Dvoje, 10 noći, jedna soba: 100 + 30 + 20 + 7 evra i 30,02 dolara.
_ALL = [
    _tax("Avio-takse", "50", _U.PER_PERSON),
    _tax("Boravišna", "1.5", _U.PER_PERSON_PER_NIGHT, payable=Payable.ON_SITE),
    _tax("Ekološka", "2", _U.PER_UNIT_PER_NIGHT, payable=Payable.NOT_STATED),
    _tax("Rezervacija", "7", _U.PER_BOOKING),
    _tax("Gorivo", "15.01", _U.PER_PERSON, currency="USD"),
    _tax("Izlet", "99", _U.PER_PERSON, kind=SurchargeKind.OPTIONAL),
]


def _ingest(
    client: TestClient,
    title: str,
    *surcharges: SurchargeIn,
    slug: str = _MINE,
    price: str = "300",
    hotel: str | None = "Vila Plava Laguna",
    starts: tuple[date, ...] = (_JULY,),
    **fields: Any,
) -> int:
    values: dict[str, Any] = {
        "product_kind": ProductKind.PACKAGE,
        "destination_raw": "Hanioti",
        "transport_type": TransportType.BUS,
        "beds": 2,
        **fields,
    }
    beds = values.pop("beds")
    room = {"room_code": f"1/{beds}", "capacity_adults": beds}
    offer = OfferIn(
        source_slug=slug,
        external_id=f"zbir-{title}",
        title=title,
        url=f"https://{slug.split('-')[0]}.rs/zbir",
        accommodation=None if hotel is None else AccommodationIn(name=hotel),
        surcharges=list(surcharges),
        departures=[
            DepartureIn(
                start_date=start,
                end_date=start + timedelta(days=10),
                transport_type=values["transport_type"],
                prices=[PriceIn(amount=Decimal(price), **room)],
            )
            for start in starts
        ],
        **values,
    )
    run_id = client.post("/internal/runs", json={"source_slug": slug}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=slug, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text
    with psycopg.connect(DATABASE_URL or "") as conn:
        found = conn.execute("SELECT id FROM offer WHERE title = %s", (title,)).fetchone()
    assert found is not None
    return int(found[0])


def _get(client: TestClient, path: str, **params: Any) -> Any:
    response = client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _titles(client: TestClient, **params: Any) -> list[str]:
    found = _get(client, "/api/search", destinationSlug="hanioti", **params)
    return [card["title"] for card in found["data"]]


def _without_rooms(price: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in price.items() if name != "rooms"}


@pytest.mark.parametrize("currency", ["EUR", "RSD"])
@pytest.mark.parametrize("party", _PARTIES, ids=["indeks", "solver", "dete"])
def test_isti_iznos_na_svakom_mestu(
    client: TestClient, party: dict[str, Any], currency: str
) -> None:
    beds = _travellers(party)
    offer_id = _ingest(client, "Sa doplatama", *_ALL, beds=beds)
    other_id = _ingest(client, "Druga", slug=_OTHER, beds=beds)
    asked = {**party, "currency": currency}

    (card,) = (
        c
        for c in _get(client, "/api/search", destinationSlug="hanioti", **asked)["data"]
        if c["offerId"] == offer_id
    )
    price = card["price"]
    travellers = _travellers(party)
    base = 300 * travellers
    if currency == "EUR":
        eur = Decimal(base + 50 * travellers + 15 * travellers + 20 + 7)
        usd = Decimal("15.01") * travellers * Decimal("100.123456") / Decimal("117.2")
        assert price["totalAmount"] == str((eur + usd).quantize(Decimal("0.01")))
        assert price["baseAmount"] == f"{base}.00"
        assert price["onSiteAmount"] == f"{15 * travellers}.00"
        assert price["notStatedAmount"] == "20.00"
    parts = ("inAdvanceAmount", "onSiteAmount", "notStatedAmount")
    assert sum(Decimal(price[name]) for name in parts) == Decimal(price["totalAmount"])
    listed = [(item["name"], item["unit"]) for item in price["surchargeItems"]]
    assert listed == [(s.name, s.unit.value) for s in _ALL[:5]]

    (departure,) = _get(client, f"/api/offers/{offer_id}", **asked)["departures"]
    assert departure["estimate"] == price
    per_night = (Decimal(price["totalAmount"]) / 10).quantize(Decimal("0.01"), ROUND_HALF_UP)
    assert departure["perNightAmount"] == str(per_night)
    (compared,) = _get(client, "/api/compare", ids=str(offer_id), **asked)["data"]
    assert compared["offer"]["departure"]["estimate"] == price
    (same,) = _get(client, f"/api/offers/{other_id}", **asked)["sameAccommodation"]["offers"]
    assert same["offerId"] == offer_id
    assert same["price"] == _without_rooms(price)

    # Filter i broj ponuda gledaju isti iznos: na granici ulazi, a za paru ispod nje ne.
    total = Decimal(price["totalAmount"])
    cent = Decimal("0.01")
    if currency == "RSD":
        assert "Sa doplatama" in _titles(client, priceMin=total, priceMax=total, **asked)
        assert "Sa doplatama" not in _titles(client, priceMax=total - cent, **asked)
        assert "Sa doplatama" not in _titles(client, priceMin=total + cent, **asked)
    assert "Sa doplatama" not in _titles(client, priceMax=total - 1, **asked)
    assert "Sa doplatama" in _titles(client, priceMax=total + 1, **asked)


@pytest.mark.parametrize("party", _PARTIES, ids=["indeks", "solver", "dete"])
def test_redosled_i_predlozi_koriste_iznos_sa_doplatama(
    client: TestClient, party: dict[str, Any]
) -> None:
    """Prva ima nižu osnovnu cenu, a sa taksom je skuplja."""
    travellers = _travellers(party)
    tax = _tax("Taksa", "20", _U.PER_PERSON)
    _ingest(client, "Sa taksom", tax, price="290", hotel="Vila A", beds=travellers)
    _ingest(client, "Bez takse", price="300", hotel="Vila B", beds=travellers)
    assert _titles(client, **party) == ["Bez takse", "Sa taksom"]
    assert _titles(client, sortDir="DESC", **party) == ["Sa taksom", "Bez takse"]

    # Predlog za drugi datum broji samo ponude koje i sa doplatama staju u granicu.
    answer = _get(
        client,
        "/api/search/suggestions",
        destinationSlug="hanioti",
        dateFrom="2097-07-02",
        dateTo="2097-07-02",
        priceMax=305 * travellers,
        **party,
    )
    dates = [s["offers"] for s in answer["suggestions"] if s["kind"] == "DATES"]
    assert dates and set(dates) == {1}, answer


@pytest.mark.parametrize("party", _PARTIES, ids=["indeks", "solver", "dete"])
@pytest.mark.parametrize("direction", ["ASC", "DESC"])
def test_kod_iste_cene_prva_je_ponuda_bez_nepoznate_doplate(
    client: TestClient, party: dict[str, Any], direction: str
) -> None:
    unknown = _tax("Osiguranje", None, _U.PER_PERSON)
    beds = _travellers(party)
    _ingest(client, "Nepoznato", unknown, hotel="Vila A", beds=beds)
    _ingest(client, "Poznato", hotel="Vila B", beds=beds)
    assert _titles(client, sortDir=direction, **party) == ["Poznato", "Nepoznato"]
    (_, card) = _get(client, "/api/search", destinationSlug="hanioti", **party)["data"]
    assert card["price"]["unknownSurcharges"] == [
        {
            "name": "Osiguranje",
            "reason": "NO_AMOUNT",
            "agencyAmount": None,
            "agencyCurrency": "EUR",
        }
    ]


@pytest.mark.parametrize("party", _PARTIES, ids=["indeks", "solver", "dete"])
def test_kod_iste_cene_ponudu_predstavlja_termin_bez_nepoznate_doplate(
    client: TestClient, party: dict[str, Any]
) -> None:
    later = _JULY + timedelta(days=7)
    offer_id = _ingest(
        client, "Dva termina", starts=(_JULY, later), beds=_travellers(party)
    )
    with psycopg.connect(DATABASE_URL or "") as conn:
        conn.execute(
            "INSERT INTO surcharge (offer_id, departure_id, code, name, kind, unit, payable)"
            " SELECT offer_id, id, 'OTHER', 'Taksa', 'MANDATORY', 'PER_PERSON', 'ON_SITE'"
            " FROM departure WHERE offer_id = %s AND start_date = %s",
            (offer_id, _JULY),
        )
        conn.execute(
            "UPDATE departure_price_index i SET surcharges_unknown = TRUE FROM departure d"
            " WHERE d.id = i.departure_id AND d.offer_id = %s AND d.start_date = %s",
            (offer_id, _JULY),
        )
    (card,) = _get(client, "/api/search", destinationSlug="hanioti", **party)["data"]
    assert card["departure"]["startDate"] == later.isoformat()


@pytest.mark.parametrize(
    ("party", "seats"),
    [({"adults": 3}, 3), ({"adults": 2, "childAges": 5}, 3), ({"adults": 1, "rooms": 1}, 1)],
    ids=["odrasli", "dete", "sam"],
)
def test_doplata_po_rezervaciji_na_prevozu_se_ne_mnozi(
    client: TestClient, party: dict[str, Any], seats: int
) -> None:
    bus: dict[str, Any] = {
        "slug": _OTHER,
        "hotel": None,
        "product_kind": ProductKind.TRANSPORT,
        "beds": 1,
    }
    _ingest(client, "Smeštaj", transport_type=TransportType.OWN, beds=seats)
    # Za jednog je prvi autobus skuplji (60 + 10 prema 65), a za troje jeftiniji (190 prema 195).
    _ingest(client, "Bus sa taksom", _tax("Karta", "10", _U.PER_BOOKING), price="60", **bus)
    _ingest(client, "Bus bez takse", price="65", **bus)

    (card,) = _get(client, "/api/search", destinationSlug="hanioti", **party)["data"]
    totals = [(o["title"], o["price"]["totalAmount"]) for o in card["transportOptions"]]
    with_tax, plain = ("Bus sa taksom", f"{60 * seats + 10}.00"), (
        "Bus bez takse",
        f"{65 * seats}.00",
    )
    assert totals == ([with_tax, plain] if seats == 3 else [plain, with_tax])


def test_da_li_ijedna_cena_sadrzi_doplate(client: TestClient) -> None:
    """Dok nema nijedne obavezne doplate, sajt sme da piše da su cene bez doplata."""

    def flags(offer_id: int) -> set[bool]:
        return {
            _get(client, "/api/search", destinationSlug="pefkohori")["surchargesInPrices"],
            _get(client, "/api/search", childAges=5, dateFrom=_JULY)["surchargesInPrices"],
            _get(client, f"/api/offers/{offer_id}")["surchargesInPrices"],
            _get(client, "/api/compare", ids=str(offer_id))["surchargesInPrices"],
        }

    offer_id = _ingest(client, "Prva", _tax("Izlet", "9", _U.PER_PERSON, kind="OPTIONAL"))
    assert flags(offer_id) == {False}
    _ingest(client, "Druga", _tax("Taksa", "9", _U.PER_PERSON), slug=_OTHER, hotel="Vila B")
    assert flags(offer_id) == {True}


def test_cena_po_nocenju_samo_kad_se_zna_broj_nocenja(client: TestClient) -> None:
    """Tačno na dve decimale; bez noćenja nema čime da se deli. U listi i poređenju je nema."""
    offer_id = _ingest(client, "Sa noćenjima", price="100", beds=1)
    zero = _ingest(client, "Bez noćenja", price="100", beds=1, hotel="Vila B")
    with psycopg.connect(DATABASE_URL or "") as conn:
        conn.execute("UPDATE departure SET nights = 3 WHERE offer_id = %s", (offer_id,))
        conn.execute("UPDATE departure SET nights = 0 WHERE offer_id = %s", (zero,))

    def per_night(offer: int) -> Any:
        (departure,) = _get(client, f"/api/offers/{offer}", adults=1)["departures"]
        assert departure["estimate"]["totalAmount"] == "100.00"
        return departure["perNightAmount"]

    assert (per_night(offer_id), per_night(zero)) == ("33.33", None)
    cards = _get(client, "/api/search", destinationSlug="hanioti", adults=1)["data"]
    compared = _get(client, "/api/compare", ids=str(offer_id), adults=1)["data"]
    assert cards and "perNightAmount" not in str((cards, compared))
