"""`GET /api/search` nad oba prava fixture-a (docs/design/search-v1.md, odeljak 5).

Očekivane cene i datumi su pročitani iz fixture stranica, ne iz koda koji se testira.
Dan pretrage je 16.08.2026, pa su kod Vile Penny dva termina već prošla.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from travelcore.enums import ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn
from travelscrape.adapters.oktopod import parse_hotel_page
from travelscrape.adapters.soleazur import parse_price_page

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_FIXTURES = Path(__file__).resolve().parents[3] / "apps" / "scrapers" / "tests" / "fixtures"
_TODAY = date(2026, 8, 16)

PENNY = "VILA PENNY, HANIOTI — autobus"
RIDOS_OWN = "Ridos house, Neos Marmaras — sopstveni prevoz"
RIDOS_BUS = "Ridos house, Neos Marmaras — bus"
ANDREW_OWN = "Andrew's studios, Kefalonija — sopstveni prevoz"
ANDREW_PLANE = "Andrew's studios, Kefalonija — avion"
ELEANNA = "Vila Eleanna, Kefalonija — avion"
ZAHARULA_PLANE = "Vila Zaharula, Lassi, Kefalonija — avion"
ZAHARULA_OWN = "Vila Zaharula, Lassi, Kefalonija — sopstveni prevoz"


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.search.router import today_in_belgrade

    app.dependency_overrides[today_in_belgrade] = lambda: _TODAY
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def catalog(client: TestClient) -> Iterator[str]:
    """U pretrazi su samo ponude iz oba fixture-a. Ostale se gase i posle testa vraćaju.

    Daje sufiks: sve ponude čiji `external_id` njime završava brišu se posle testa.
    """

    suffix = uuid.uuid4().hex[:8]
    with _db() as conn:
        others = [r[0] for r in conn.execute("SELECT id FROM offer WHERE is_active").fetchall()]
        conn.execute("UPDATE offer SET is_active = FALSE WHERE id = ANY(%s)", (others,))

    soleazur = (_FIXTURES / "soleazur" / "display_prices.html").read_text(encoding="utf-8")
    oktopod = (_FIXTURES / "oktopod" / "putovanje_vila_penny.html").read_text(encoding="utf-8")
    penny_url = "https://www.oktopod.rs/sr/putovanje/vila-penny-hanioti/8339"
    try:
        for slug, offers in (
            ("soleazur-grcka", parse_price_page(soleazur)),
            ("oktopod-grcka", parse_hotel_page(oktopod, penny_url, reference=_TODAY)),
        ):
            _ingest(client, slug, offers, suffix)
        yield suffix
    finally:
        with _db() as conn:
            conn.execute("DELETE FROM offer WHERE external_id LIKE %s", (f"%-{suffix}",))
            conn.execute("UPDATE offer SET is_active = TRUE WHERE id = ANY(%s)", (others,))


def _ingest(client: TestClient, slug: str, offers: list[OfferIn], suffix: str) -> None:
    from travelapi.config import settings

    headers = {"X-Api-Key": settings.ingest_api_key}
    run = client.post("/internal/runs", json={"source_slug": slug}, headers=headers)
    batch = IngestBatch(
        run_id=run.json()["run_id"],
        source_slug=slug,
        offers=[
            o.model_copy(update={"external_id": f"{o.external_id}-{suffix}"}) for o in offers
        ],
    )
    result = client.post(
        "/internal/ingest/offers", json=batch.model_dump(mode="json"), headers=headers
    )
    assert result.json()["created"] == len(offers), result.text


@contextmanager
def _db() -> Iterator[psycopg.Connection[Any]]:
    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL) as conn:
        yield conn


def _search(client: TestClient, **params: object) -> dict[str, Any]:
    response = client.get("/api/search", params={k: str(v) for k, v in params.items()})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _titles(body: dict[str, Any]) -> list[str]:
    return [card["title"] for card in body["data"]]


# --------------------------------------------------------------------------- cena i oblik


@pytest.mark.usefixtures("catalog")
def test_vila_penny_za_dvoje(client: TestClient) -> None:
    body = _search(
        client, destinationSlug="hanioti", dateFrom="2027-05-20", dateTo="2027-05-20", adults=2
    )
    (card,) = body.pop("data")
    destination = body.pop("destination")
    body.pop("exchangeRate")  # test_kurs_je_u_odgovoru_sa_izvorom_i_datumom
    assert destination == card["destination"]
    assert (destination["slug"], destination["nameSr"]) == ("hanioti", "Hanioti")
    assert body == {
        "accommodation": None,
        "surchargesInPrices": False,
        "total": 1,
        "page": 1,
        "pageSize": 20,
        "totalPages": 1,
        "hasNext": False,
        "unpricedOffers": 0,
        "unavailableOffers": 0,
        "agencyCount": 1,
    }
    assert card["state"] == "ACTIVE"
    assert card["price"] == {
        "totalAmount": "340.00",
        "perPersonAmount": "170.00",
        "currency": "EUR",
        "agencyTotalAmount": "340.00",
        "agencyCurrency": "EUR",
        "adults": 2,
        "childAges": [],
        "childPricing": None,
        "childAgeOn": None,
        "assumedChildAge": None,
        "rooms": [{"roomCode": "1/2-std", "roomName": "1/2 STD", "count": 1}],
        "baseAmount": "340.00",
        "surchargeItems": [],
        "unknownSurcharges": [],
        "inAdvanceAmount": "340.00",
        "onSiteAmount": "0.00",
        "notStatedAmount": "0.00",
    }
    assert card["title"] == PENNY
    assert card["url"] == "https://www.oktopod.rs/sr/putovanje/vila-penny-hanioti/8339"
    assert set(card["agency"]) == {"name", "slug"}
    assert card["accommodation"]["name"] == "VILA PENNY"
    assert card["destination"]["slug"] == "hanioti"
    assert card["departure"]["startDate"] == "2027-05-20"
    assert card["departure"]["endDate"] == "2027-05-30"
    assert card["departure"]["nights"] == 10
    assert card["departure"]["transportType"] == "BUS"
    assert card["matchingDepartures"] == 1
    assert card["lastSeenAt"]


@pytest.mark.usefixtures("catalog")
def test_bez_cene_za_jednog_odraslog_ponude_se_samo_broje(client: TestClient) -> None:
    body = _search(client, adults=1)
    assert (body["data"], body["total"], body["unpricedOffers"]) == ([], 0, 8)


@pytest.mark.usefixtures("catalog")
def test_obavezna_doplata_se_oznacava(client: TestClient) -> None:
    def flag() -> bool:
        (card,) = _search(client, destinationSlug="hanioti")["data"]
        return bool(card["price"]["unknownSurcharges"])

    with _db() as conn:
        conn.execute(
            "INSERT INTO surcharge (offer_id, name, kind) "
            "SELECT id, 'Klima', 'OPTIONAL' FROM offer WHERE title = %s AND is_active",
            (PENNY,),
        )
    assert flag() is False
    with _db() as conn:
        conn.execute("UPDATE surcharge SET kind = 'MANDATORY' WHERE name = 'Klima'")
    assert flag() is True


# --------------------------------------------------------------------------- šta ne izlazi


@pytest.mark.usefixtures("catalog")
@pytest.mark.parametrize(
    ("hide", "restore"),
    [
        pytest.param(
            "UPDATE source SET is_enabled = FALSE WHERE slug = 'oktopod-grcka'",
            "UPDATE source SET is_enabled = TRUE WHERE slug = 'oktopod-grcka'",
            id="iskljucen izvor",
        ),
        pytest.param(
            "UPDATE agency SET is_active = FALSE WHERE id = "
            "(SELECT agency_id FROM source WHERE slug = 'oktopod-grcka')",
            "UPDATE agency SET is_active = TRUE WHERE id = "
            "(SELECT agency_id FROM source WHERE slug = 'oktopod-grcka')",
            id="neaktivna agencija",
        ),
        pytest.param(
            f"UPDATE offer SET is_active = FALSE WHERE title = '{PENNY}'",
            None,
            id="neaktivna ponuda",
        ),
        pytest.param(
            "UPDATE offer SET last_seen_at = now() - interval '97 hours' "
            f"WHERE title = '{PENNY}'",
            None,
            id="nevidjena duze od 96 sati",
        ),
        pytest.param(
            "UPDATE departure SET sold_out_at = now() - interval '31 days' WHERE offer_id IN "
            f"(SELECT id FROM offer WHERE title = '{PENNY}')",
            None,
            id="rasprodati termini stariji od 30 dana",
        ),
    ],
)
def test_ne_izlazi(client: TestClient, hide: str, restore: str | None) -> None:
    before = _search(client)
    assert PENNY in _titles(before)
    try:
        with _db() as conn:
            conn.execute(hide)
        after = _search(client)
    finally:
        if restore is not None:
            with _db() as conn:
                conn.execute(restore)
    assert _titles(after) == [t for t in _titles(before) if t != PENNY]
    assert after["total"] == before["total"] - 1
    assert after["unpricedOffers"] == before["unpricedOffers"]


@pytest.mark.usefixtures("catalog")
def test_ponuda_vidjena_pre_95_sati_jos_izlazi(client: TestClient) -> None:
    with _db() as conn:
        conn.execute(
            "UPDATE offer SET last_seen_at = now() - interval '95 hours' WHERE title = %s",
            (PENNY,),
        )
    assert PENNY in _titles(_search(client))


@pytest.mark.usefixtures("catalog")
def test_prosli_termin_ne_izlazi_ni_kad_se_trazi(client: TestClient) -> None:
    body = _search(client, destinationSlug="hanioti", dateFrom="2026-06-01", dateTo="2026-08-10")
    assert (body["data"], body["unpricedOffers"]) == ([], 0)
    (card,) = _search(client, destinationSlug="hanioti", dateFrom="2026-06-01")["data"]
    assert card["matchingDepartures"] == 8  # deset termina, dva prošla


# --------------------------------------------------------------------------- destinacija


@pytest.mark.usefixtures("catalog")
def test_destinacija_ukljucuje_podredjena_mesta(client: TestClient) -> None:
    def found(slug: str) -> set[str]:
        return set(_titles(_search(client, destinationSlug=slug, adults=4)))

    assert found("halkidiki") == {PENNY, RIDOS_BUS}
    assert found("sitonija") == found("neos-marmaras") == {RIDOS_BUS}
    assert found("hanioti") == {PENNY}


@pytest.mark.usefixtures("catalog")
def test_kefalonija_se_nalazi_i_po_grckoj(client: TestClient) -> None:
    kefalonija = _search(client, destinationSlug="kefalonija")
    assert set(_titles(kefalonija)) == {ANDREW_OWN, ANDREW_PLANE, ZAHARULA_PLANE}
    assert kefalonija["unpricedOffers"] == 2  # Eleanna i Zaharula sopstvenim prevozom
    assert {c["destination"]["slug"] for c in kefalonija["data"]} == {"kefalonija"}

    greece = _search(client, destinationSlug="grcka")
    assert set(_titles(greece)) == {PENNY, ANDREW_OWN, ANDREW_PLANE, ZAHARULA_PLANE}
    assert greece["total"] + greece["unpricedOffers"] == 8  # sve ponude iz oba fixture-a


@pytest.mark.usefixtures("catalog")
def test_destinacija_po_id_isto_kao_po_slugu(client: TestClient) -> None:
    with _db() as conn:
        row = conn.execute("SELECT id FROM destination WHERE slug = 'halkidiki'").fetchone()
    assert row is not None
    by_id = _search(client, destinationId=row[0], adults=4)
    assert by_id == _search(client, destinationSlug="halkidiki", adults=4)
    assert by_id["total"] == 2


@pytest.mark.parametrize("params", [{"destinationSlug": "nema-me"}, {"destinationId": 2**62}])
def test_nepoznata_destinacija_je_404(client: TestClient, params: dict[str, Any]) -> None:
    response = client.get("/api/search", params=params)
    assert response.status_code == 404
    assert response.json()["code"] == "destination_not_found"


# --------------------------------------------------------------------------- filteri


@pytest.mark.usefixtures("catalog")
def test_granice_datuma_su_ukljucene(client: TestClient) -> None:
    def start_dates(**params: object) -> list[str]:
        body = _search(client, destinationSlug="hanioti", **params)
        return [card["departure"]["startDate"] for card in body["data"]]

    assert start_dates(dateFrom="2027-06-08") == ["2027-06-08"]
    assert start_dates(dateFrom="2027-06-09") == []
    assert start_dates(dateTo="2026-08-28") == ["2026-08-28"]
    assert start_dates(dateTo="2026-08-27") == []


@pytest.mark.usefixtures("catalog")
def test_prevoz_i_usluga(client: TestClient) -> None:
    assert _titles(_search(client, transportType="OWN")) == [ANDREW_OWN]
    assert _titles(_search(client, transportType="BUS")) == [PENNY]
    assert _search(client, transportType="PLANE")["unpricedOffers"] == 1  # Eleanna
    assert _search(client, boardType="RO")["total"] == 4
    assert _search(client, boardType="AI")["total"] == 0


def _prices(body: dict[str, Any]) -> dict[str, str]:
    return {card["title"]: card["price"]["totalAmount"] for card in body["data"]}


@pytest.mark.usefixtures("catalog")
def test_cena_se_filtrira_po_ukupnom_iznosu_sa_granicama(client: TestClient) -> None:
    assert _prices(_search(client, priceMax="718")) == {PENNY: "320.00", ANDREW_OWN: "718.00"}
    assert _prices(_search(client, priceMax="717.99")) == {PENNY: "320.00"}
    assert set(_prices(_search(client, priceMin="718"))) == {
        ANDREW_OWN,
        ANDREW_PLANE,
        ZAHARULA_PLANE,
    }
    assert _prices(_search(client, priceMin="718", priceMax="718")) == {ANDREW_OWN: "718.00"}

    # Ista ponuda, drugi termin: prikazana cena je uvek u traženom rasponu.
    assert _prices(_search(client, priceMin="600", priceMax="700")) == {PENNY: "660.00"}


@pytest.mark.usefixtures("catalog")
def test_filter_cene_prati_broj_odraslih(client: TestClient) -> None:
    everyone = _prices(_search(client, adults=4))
    limit = min(Decimal(price) for price in everyone.values())
    cheapest = {t: p for t, p in everyone.items() if Decimal(p) == limit}
    assert limit > 320  # najniža cena za dvoje
    assert _prices(_search(client, adults=4, priceMax=limit)) == cheapest


@pytest.mark.usefixtures("catalog")
def test_uz_filter_cene_se_ne_broje_ponude_bez_cene(client: TestClient) -> None:
    body = _search(client, priceMin="0")
    assert (body["total"], body["unpricedOffers"]) == (4, 0)


def test_cena_u_drugoj_valuti_se_poredi_po_kursu(client: TestClient, catalog: str) -> None:
    price = PriceIn(room_code="1/2", amount=Decimal("11720"), currency="RSD")
    bus = _bus("Dinarska", date(2026, 9, 1))
    departure = bus.departures[0].model_copy(update={"prices": [price]})
    offer = bus.model_copy(
        update={
            "product_kind": ProductKind.PACKAGE,
            "accommodation": AccommodationIn(name="Vila Dinarska"),
            "departures": [departure],
        }
    )
    _ingest(client, "oktopod-grcka", [offer], catalog)
    # Rezervni kurs je 117,20, pa je 2 x 11.720 RSD tačno 200 EUR.
    assert _prices(_search(client, priceMax="200")) == {"Dinarska": "200.00"}
    assert _prices(_search(client, priceMax="199.99")) == {}
    # U dinarima se ne preračunava ništa: iznos je onaj koji piše agencija.
    (card,) = _search(client, priceMax="23440", currency="RSD")["data"]
    assert (card["price"]["totalAmount"], card["price"]["agencyTotalAmount"]) == (
        "23440.00",
        "23440.00",
    )


# --------------------------------------------------------------------------- valuta prikaza

_CENT = Decimal("0.01")


def test_evro_iz_dinara_se_zaokruzuje_od_pola_pare_navise(client: TestClient, catalog: str) -> None:
    """11.722,93 RSD po kursu 117,20 je tačno 100,025 EUR: prikazuje se 100,03, ne 100,02."""
    price = PriceIn(
        room_code="1/1", capacity_adults=1, amount=Decimal("11722.93"), currency="RSD"
    )
    bus = _bus("Dinarska", date(2026, 9, 1))
    departure = bus.departures[0].model_copy(update={"prices": [price]})
    offer = bus.model_copy(
        update={
            "product_kind": ProductKind.PACKAGE,
            "accommodation": AccommodationIn(name="Vila Dinarska"),
            "departures": [departure],
        }
    )
    _ingest(client, "oktopod-grcka", [offer], catalog)
    assert _prices(_search(client, adults="1"))["Dinarska"] == "100.03"


@pytest.mark.usefixtures("catalog")
def test_kurs_je_u_odgovoru_sa_izvorom_i_datumom(client: TestClient) -> None:
    """Test baza nema kursnu listu, pa važi okvirni kurs iz podešavanja, sa danom kad je upisan."""
    for currency in ("EUR", "RSD"):
        body = _search(client, currency=currency)
        assert body["exchangeRate"] == {
            "eurRsd": "117.200000",
            "source": "FALLBACK",
            "published": "2026-12-19",
        }


@pytest.mark.usefixtures("catalog")
@pytest.mark.parametrize("params", [{}, {"childAges": "5"}])
def test_cene_u_dinarima_su_iste_ponude_istim_redom(
    client: TestClient, params: dict[str, str]
) -> None:
    eur = _search(client, pageSize=100, **params)
    rsd = _search(client, pageSize=100, currency="RSD", **params)
    rate = Decimal(rsd["exchangeRate"]["eurRsd"])
    assert [c["offerId"] for c in rsd["data"]] == [c["offerId"] for c in eur["data"]]
    assert rsd["data"]
    for in_eur, in_rsd in zip(eur["data"], rsd["data"], strict=True):
        agency = Decimal(in_eur["price"]["totalAmount"])
        total = (agency * rate).quantize(_CENT, rounding=ROUND_HALF_UP)
        travelers = in_rsd["price"]["adults"] + len(in_rsd["price"]["childAges"])
        assert in_rsd["price"]["totalAmount"] == str(total)
        assert in_rsd["price"]["perPersonAmount"] == str(
            (total / travelers).quantize(_CENT, rounding=ROUND_HALF_UP)
        )
        assert in_rsd["price"]["currency"] == "RSD"
        assert (in_rsd["price"]["agencyTotalAmount"], in_rsd["price"]["agencyCurrency"]) == (
            str(agency),
            "EUR",
        )


@pytest.mark.usefixtures("catalog")
def test_filter_cene_u_dinarima(client: TestClient) -> None:
    """718 EUR je 84.149,60 RSD: granica važi u izabranoj valuti, do pare."""
    in_eur = _prices(_search(client, priceMax="718"))
    assert _prices(_search(client, priceMax="84149.60", currency="RSD")).keys() == in_eur.keys()
    below = _prices(_search(client, priceMax="84149.59", currency="RSD"))
    assert ANDREW_OWN not in below
    assert below.keys() == {PENNY}


@pytest.mark.usefixtures("catalog")
def test_broj_nocenja(client: TestClient) -> None:
    def nights(**params: object) -> set[int]:
        return {c["departure"]["nights"] for c in _search(client, **params)["data"]}

    assert nights(nightsMin=11) == {11}
    assert nights(nightsMax=7) == {7}
    assert nights(nightsMin=8, nightsMax=10) == {10}
    assert PENNY in _titles(_search(client, nightsMin=8, nightsMax=10))
    assert nights(nightsMin=12) == set()


# --------------------------------------------------------------------------- deca i broj soba


def _solver_price(
    departure_id: int, adults: int, child_ages: tuple[int, ...] = (), rooms: int | None = None
) -> str | None:
    """Cena pravo iz solvera, nad cenama termina iz baze: merilo za pretragu."""
    from psycopg.rows import dict_row

    from travelapi.pricing.occupancy import OccupancySolver, Party
    from travelapi.pricing.price_index import PRICE_OPTION_COLUMNS, price_option

    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        rows = conn.execute(
            f"""
            SELECT d.nights, {PRICE_OPTION_COLUMNS}
            FROM departure d JOIN price_option p ON p.departure_id = d.id
            WHERE d.id = %s ORDER BY p.id
            """,
            (departure_id,),
        ).fetchall()
    solution = OccupancySolver().solve(
        [price_option(row) for row in rows], Party(adults, child_ages, rooms), rows[0]["nights"]
    )
    return None if solution is None else str(solution.total)


def _party(client: TestClient, adults: int, ages: tuple[int, ...], **params: object) -> Any:
    query: dict[str, Any] = {"adults": adults, "pageSize": 100, "childAges": list(ages), **params}
    response = client.get("/api/search", params=query)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.usefixtures("catalog")
@pytest.mark.parametrize(
    ("adults", "ages", "rooms"),
    [(2, (5,), None), (2, (1, 9), None), (1, (4,), None), (4, (), 2), (3, (16,), 1), (2, (), 1)],
)
def test_cena_sa_decom_je_cena_iz_solvera(
    client: TestClient, adults: int, ages: tuple[int, ...], rooms: int | None
) -> None:
    extra = {} if rooms is None else {"rooms": rooms}
    body = _party(client, adults, ages, **extra)
    assert body["data"]
    for card in body["data"]:
        expected = _solver_price(card["departure"]["departureId"], adults, ages, rooms)
        assert card["price"]["totalAmount"] == expected, card["title"]
        assert card["price"]["childAges"] == list(ages)
        assert card["price"]["adults"] == adults
    # Sve cene su u evrima, pa je redosled po iznosu isti kao po RSD.
    totals = [Decimal(card["price"]["totalAmount"]) for card in body["data"]]
    assert totals == sorted(totals)


@pytest.mark.usefixtures("catalog")
def test_filter_cene_sa_detetom_gleda_cenu_za_ceo_sastav(client: TestClient) -> None:
    """C7: granice važe za ukupnu cenu sastava, ne za cenu dvoje odraslih (search-v2, 5.2)."""
    totals = {
        card["offerId"]: Decimal(card["price"]["totalAmount"])
        for card in _party(client, 2, (5,))["data"]
    }
    adults = {
        card["offerId"]: Decimal(card["price"]["totalAmount"])
        for card in _search(client, adults=2, pageSize=100)["data"]
    }
    # Granica između najjeftinije i najskuplje cene sa detetom, pa deo ponuda otpada.
    low, high = sorted(totals.values())[1], sorted(totals.values())[-2]
    assert low < high
    found = _party(client, 2, (5,), priceMin=str(low), priceMax=str(high))["data"]
    shown = {card["offerId"]: Decimal(card["price"]["totalAmount"]) for card in found}
    assert all(low <= total <= high for total in shown.values())
    assert {o for o, total in totals.items() if low <= total <= high} <= set(shown)
    # Samo gornja granica, na najnižoj ceni: ostaju samo ponude sa tom cenom.
    cheapest = min(totals.values())
    under = _party(client, 2, (5,), priceMax=str(cheapest))["data"]
    assert {card["offerId"] for card in under} == {o for o, t in totals.items() if t == cheapest}
    # Bar jedna ponuda je unutra po ceni sa detetom, a van granica po ceni za odrasle, ili obrnuto:
    # inače test ne bi razlikovao ta dva filtera.
    assert any(
        (low <= totals[o] <= high) != (low <= adults[o] <= high) for o in totals if o in adults
    ) or any(o not in adults for o in shown)


@pytest.mark.usefixtures("catalog")
def test_dete_otvara_termine_bez_sobe_za_dvoje(client: TestClient) -> None:
    """search-v2.md, odeljak 10, test 2: za 2 odrasla ove ponude nemaju cenu."""
    adults_only = _titles(_search(client, adults=2, pageSize=100))
    assert ELEANNA not in adults_only

    family = _party(client, 2, (5,))
    (eleanna,) = [c for c in family["data"] if c["title"] == ELEANNA]
    assert eleanna["price"]["totalAmount"] == "1497.00"

    ridos = _party(client, 2, (5,), dateFrom="2026-09-07", dateTo="2026-09-07", transportMode="OWN")
    assert {c["price"]["totalAmount"] for c in ridos["data"] if "Ridos" in c["title"]} == {"627.00"}
    assert all(
        "Ridos" not in t
        for t in _titles(_search(client, adults=2, dateFrom="2026-09-07", dateTo="2026-09-07"))
    )


@pytest.mark.usefixtures("catalog")
def test_dete_bez_cene_agencije_je_po_ceni_odraslog(client: TestClient) -> None:
    (card,) = [c for c in _party(client, 2, (5,))["data"] if c["title"] == ELEANNA]
    price = card["price"]
    assert price["childPricing"] == "AS_ADULT"  # nijedan fixture nema dečju cenu
    assert price["childAges"] == [5]
    assert price["perPersonAmount"] == "499.00"  # 1497 / 3, i dete je putnik


@pytest.mark.usefixtures("catalog")
def test_broj_soba_je_tacan(client: TestClient) -> None:
    """search-v2.md, odeljak 8: za 4 odrasla i dve sobe cenu ima manje termina nego bez broja."""

    def priced(body: dict[str, Any]) -> int:
        return sum(card["matchingDepartures"] for card in body["data"])

    free = priced(_search(client, adults=4, pageSize=100))
    two_rooms = _party(client, 4, (), rooms=2)
    assert priced(two_rooms) < free
    for card in two_rooms["data"]:
        assert sum(room["count"] for room in card["price"]["rooms"]) == 2


@pytest.mark.usefixtures("catalog")
def test_preko_granice_racunanja_je_422(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi.config import settings

    monkeypatch.setattr(settings, "search_party_max_candidates", 1)
    response = client.get("/api/search", params={"childAges": 7, "adults": 2})
    assert response.status_code == 422, response.text[:300]
    assert (response.json()["code"], response.json()["error"]) == (
        "search_too_broad",
        "Izaberite odredište ili datum",
    )


@pytest.mark.usefixtures("catalog")
def test_solver_staje_kad_istekne_vreme(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sat ide sekundu po čitanju, pa posle dva termina prođu tačno 2 s: tu se staje."""
    from types import SimpleNamespace

    from travelapi.search import service

    ticks = iter(range(1000))
    monkeypatch.setattr(service, "time", SimpleNamespace(monotonic=lambda: float(next(ticks))))
    solved: list[int] = []
    solve = service._solver.solve

    def counted(*args: Any) -> Any:
        solved.append(1)
        return solve(*args)

    monkeypatch.setattr(service._solver, "solve", counted)
    response = client.get("/api/search", params={"childAges": 8, "adults": 2})
    assert response.status_code == 422
    assert response.json()["code"] == "search_too_broad"
    assert len(solved) == 2


def test_prevoz_druge_agencije_za_dete_je_jos_jedno_sediste(
    client: TestClient, without_ridos_bus: str
) -> None:
    """search-v2.md, odeljak 10, test 7: broj soba ne utiče na prevoz."""
    _ingest(client, "oktopod-grcka", [_bus("Bus", date(2026, 9, 7))], without_ridos_bus)
    query = {"destinationSlug": "neos-marmaras", "dateFrom": "2026-09-07", "dateTo": "2026-09-07"}
    for params in ({"childAges": 5}, {"childAges": 5, "rooms": 1}):
        body = _party(client, 2, (), **query, **params)
        (card,) = [c for c in body["data"] if c["title"] == RIDOS_OWN]
        (option,) = card["transportOptions"]
        assert option["price"] == {
            "totalAmount": "180.00",
            "perPersonAmount": "60.00",
            "currency": "EUR",
            "agencyTotalAmount": "180.00",
            "agencyCurrency": "EUR",
            "adults": 2,
            "childAges": [5],
            "childPricing": "AS_ADULT",
            "childAgeOn": None,
            "assumedChildAge": None,
            "baseAmount": "180.00",
            "surchargeItems": [],
            "unknownSurcharges": [],
            "inAdvanceAmount": "180.00",
            "onSiteAmount": "0.00",
            "notStatedAmount": "0.00",
        }


# --------------------------------------------------------------------------- način prevoza


def _bus(title: str, *starts: date, destination: str = "Halkidiki", **changes: Any) -> OfferIn:
    """Sintetička ponuda prevoza, 60 EUR po osobi: nijedan adapter je danas ne daje."""
    return OfferIn(
        source_slug="sinteticki",
        external_id=title,
        product_kind=ProductKind.TRANSPORT,
        title=title,
        url="https://oktopod.rs/bus",
        destination_raw=destination,
        transport_type=TransportType.BUS,
        departures=[
            DepartureIn(
                start_date=start,
                end_date=start + timedelta(days=10),
                transport_type=TransportType.BUS,
                departure_place_raw="Beograd",
                prices=[PriceIn(room_code="sedište", capacity_adults=1, amount=Decimal("60"))],
            )
            for start in starts
        ],
        **changes,
    )


@pytest.fixture
def without_ridos_bus(catalog: str) -> str:
    """Agencija za Ridos house nudi samo smeštaj. Daje isti sufiks kao `catalog`."""
    with _db() as conn:
        conn.execute("UPDATE offer SET is_active = FALSE WHERE title = %s", (RIDOS_BUS,))
    return catalog


def _ridos_own(client: TestClient, **params: object) -> dict[str, Any]:
    """Četvoro u Ridos house sopstvenim prevozom: najjeftiniji termin je 07.09. do 17.09.

    U načinu AGENCY red postoji samo uz `without_ridos_bus`.
    """
    body = _search(client, destinationSlug="neos-marmaras", adults=4, **params)
    (card,) = [c for c in body["data"] if c["title"] == RIDOS_OWN]
    assert (card["departure"]["startDate"], card["departure"]["endDate"]) == (
        "2026-09-07",
        "2026-09-17",
    )
    return dict(card)


def test_prevoz_druge_agencije_uz_smestaj(client: TestClient, without_ridos_bus: str) -> None:
    _ingest(
        client,
        "oktopod-grcka",
        [
            _bus("Bus na dan polaska", date(2026, 9, 7)),
            _bus("Bus poslednjeg dana", date(2026, 9, 17)),
            _bus("Bus noć ranije", date(2026, 9, 6)),
            _bus("Bus dva dana ranije", date(2026, 9, 5)),
            _bus("Bus dan posle", date(2026, 9, 18)),
            _bus("Bus za susedno mesto", date(2026, 9, 7), destination="Hanioti"),
        ],
        without_ridos_bus,
    )
    same_agency = _bus("Bus iste agencije", date(2026, 9, 7)).model_copy(
        update={"url": "https://soleazur.rs/bus"}
    )
    _ingest(client, "soleazur-grcka", [same_agency], without_ridos_bus)

    card = _ridos_own(client)
    assert card["transportIncluded"] is False
    assert card["price"]["totalAmount"] == "836.00"  # bez prevoza, ne sabira se
    night, first, last = card["transportOptions"]
    assert (night["title"], night["departure"]["startDate"]) == ("Bus noć ranije", "2026-09-06")
    assert (first["title"], last["title"]) == ("Bus na dan polaska", "Bus poslednjeg dana")
    assert first["url"] == "https://oktopod.rs/bus"
    assert first["agency"]["slug"] == "oktopod-travel"
    assert first["departure"]["startDate"] == "2026-09-07"
    assert first["departure"]["departurePlaceRaw"] == "Beograd"
    assert first["price"] == {
        "totalAmount": "240.00",
        "perPersonAmount": "60.00",
        "currency": "EUR",
        "agencyTotalAmount": "240.00",
        "agencyCurrency": "EUR",
        "adults": 4,
        "childAges": [],
        "childPricing": None,
        "childAgeOn": None,
        "assumedChildAge": None,
        "baseAmount": "240.00",
        "surchargeItems": [],
        "unknownSurcharges": [],
        "inAdvanceAmount": "240.00",
        "onSiteAmount": "0.00",
        "notStatedAmount": "0.00",
    }


def test_iz_jedne_ponude_prevoza_uzima_se_prvi_polazak_u_terminu(
    client: TestClient, without_ridos_bus: str
) -> None:
    starts = [date(2026, 9, 1), date(2026, 9, 10), date(2026, 9, 8)]
    _ingest(client, "oktopod-grcka", [_bus("Redovna linija", *starts)], without_ridos_bus)
    (option,) = _ridos_own(client)["transportOptions"]
    assert option["departure"]["startDate"] == "2026-09-08"


def test_nocni_polazak_vazi_i_kad_je_pre_trazenog_datuma(
    client: TestClient, without_ridos_bus: str
) -> None:
    _ingest(client, "oktopod-grcka", [_bus("Noćni", date(2026, 9, 6))], without_ridos_bus)
    (option,) = _ridos_own(client, dateFrom="2026-09-07")["transportOptions"]
    assert option["title"] == "Noćni"


def test_nocni_polazak_koji_je_prosao_se_ne_nudi(
    client: TestClient, without_ridos_bus: str
) -> None:
    """Smeštaj počinje danas, a autobus je krenuo juče."""
    from travelapi.app import app
    from travelapi.search.router import today_in_belgrade

    starts = [date(2026, 9, 6), date(2026, 9, 7)]
    _ingest(client, "oktopod-grcka", [_bus("Redovna linija", *starts)], without_ridos_bus)
    app.dependency_overrides[today_in_belgrade] = lambda: date(2026, 9, 7)
    (option,) = _ridos_own(client)["transportOptions"]
    assert option["departure"]["startDate"] == "2026-09-07"


def test_prevoz_bez_cene_za_trazeni_broj_se_ipak_prikazuje(
    client: TestClient, without_ridos_bus: str
) -> None:
    double = _bus("Bus", date(2026, 9, 7))
    price = double.departures[0].prices[0]
    double.departures[0].prices[0] = price.model_copy(
        update={"capacity_adults": 3, "capacity_total": 3}
    )
    _ingest(client, "oktopod-grcka", [double], without_ridos_bus)
    (option,) = _ridos_own(client)["transportOptions"]
    assert option["price"] is None


def test_iskljucen_izvor_ne_daje_ni_prevoz(client: TestClient, without_ridos_bus: str) -> None:
    _ingest(client, "oktopod-grcka", [_bus("Bus", date(2026, 9, 7))], without_ridos_bus)
    assert len(_ridos_own(client)["transportOptions"]) == 1
    try:
        with _db() as conn:
            conn.execute("UPDATE source SET is_enabled = FALSE WHERE slug = 'oktopod-grcka'")
        assert _ridos_own(client)["transportOptions"] == []
    finally:
        with _db() as conn:
            conn.execute("UPDATE source SET is_enabled = TRUE WHERE slug = 'oktopod-grcka'")


def test_nacin_prevoza_bira_ponude(client: TestClient, catalog: str) -> None:
    _ingest(client, "oktopod-grcka", [_bus("Bus", date(2026, 9, 7))], catalog)

    agency = _search(client, destinationSlug="halkidiki", adults=4)
    assert agency == _search(client, destinationSlug="halkidiki", adults=4, transportMode="AGENCY")
    # Sam prevoz nije red rezultata, ni u spisku ni u zbiru.
    # Ridos house izlazi jednom: agencija za iste termine nudi i autobus.
    assert sorted(_titles(agency)) == sorted([PENNY, RIDOS_BUS])
    assert (agency["total"], agency["unpricedOffers"]) == (2, 0)
    assert all(c["transportIncluded"] and not c["transportOptions"] for c in agency["data"])

    own = _search(client, destinationSlug="halkidiki", adults=4, transportMode="OWN")
    (card,) = own["data"]
    assert (card["title"], card["price"]["totalAmount"]) == (RIDOS_OWN, "836.00")
    assert (card["transportIncluded"], card["transportOptions"]) == (False, [])
    assert own["total"] == 1


@pytest.mark.usefixtures("catalog")
@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            "UPDATE departure SET start_date = start_date + 1, end_date = end_date + 1 "
            "WHERE offer_id IN (SELECT id FROM offer WHERE title = %s)",
            id="drugi datum",
        ),
        pytest.param(
            "UPDATE departure SET end_date = end_date + 1, nights = nights + 1 "
            "WHERE offer_id IN (SELECT id FROM offer WHERE title = %s)",
            id="drugi broj nocenja",
        ),
        pytest.param(
            "UPDATE offer SET accommodation_id = NULL WHERE title = %s", id="drugi smestaj"
        ),
        pytest.param(
            "UPDATE offer SET agency_id = (SELECT id FROM agency WHERE slug = 'oktopod-travel') "
            "WHERE title = %s",
            id="druga agencija",
        ),
        pytest.param(
            "UPDATE offer SET last_seen_at = now() - interval '97 hours' WHERE title = %s",
            id="zastarela",
        ),
        pytest.param(
            "UPDATE departure SET sold_out_at = now() "
            "WHERE offer_id IN (SELECT id FROM offer WHERE title = %s)",
            id="nedostupna",
        ),
        pytest.param(
            "DELETE FROM departure_price_index "
            "WHERE offer_id IN (SELECT id FROM offer WHERE title = %s)",
            id="bez cene",
        ),
    ],
)
def test_smestaj_ostaje_u_agency_kad_nema_odgovarajuceg_prevoza(
    client: TestClient, change: str
) -> None:
    """Red bez prevoza sklanja samo prikaziva ponuda iste agencije, smeštaja i termina."""
    assert RIDOS_OWN not in _titles(_search(client, destinationSlug="sitonija", adults=4))
    with _db() as conn:
        conn.execute(change.replace("%s", f"'{RIDOS_BUS}' AND is_active"))
    assert RIDOS_OWN in _titles(_search(client, destinationSlug="sitonija", adults=4))


@pytest.mark.usefixtures("catalog")
def test_prevoz_iz_iskljucenog_izvora_ne_sklanja_smestaj(client: TestClient) -> None:
    """Ista agencija, a autobus dolazi iz drugog, isključenog izvora."""
    slug = f"iskljucen-{uuid.uuid4().hex[:8]}"
    move = "UPDATE offer SET source_id = (SELECT id FROM source WHERE slug = %s) WHERE title = %s"
    try:
        with _db() as conn:
            conn.execute(
                "INSERT INTO source "
                "(agency_id, slug, label, base_url, adapter_key, product_kind, is_enabled) "
                "SELECT agency_id, %s, label, base_url, adapter_key, product_kind, FALSE "
                "FROM source WHERE slug = 'soleazur-grcka'",
                (slug,),
            )
            conn.execute(move, (slug, RIDOS_BUS))
        assert _titles(_search(client, destinationSlug="sitonija", adults=4)) == [RIDOS_OWN]
    finally:
        with _db() as conn:
            conn.execute(move, ("soleazur-grcka", RIDOS_BUS))
            conn.execute("DELETE FROM source WHERE slug = %s", (slug,))


@pytest.mark.usefixtures("catalog")
def test_sklanja_se_samo_termin_koji_ima_prevoz(client: TestClient) -> None:
    with _db() as conn:
        conn.execute(
            "UPDATE departure SET sold_out_at = now() WHERE start_date = '2026-09-07' "
            "AND offer_id IN (SELECT id FROM offer WHERE title = %s AND is_active)",
            (RIDOS_BUS,),
        )
    card = _ridos_own(client)
    assert card["matchingDepartures"] == 1


def test_sklanjanje_smestaja_se_radi_jednim_spajanjem(client: TestClient) -> None:
    """Sa `OR` ispred NOT EXISTS plan ima SubPlan: za svaki red čita se ceo skup, pa je pretraga
    Grčke nad 92.400 termina trajala 39 s umesto 0,6 s (docs/design/brzina-v1.md)."""
    from travelapi import db
    from travelapi.pricing.display import DisplayCurrency, display_for
    from travelapi.search import service
    from travelapi.search.models import SearchParams

    with db.transaction() as conn:
        display = display_for(conn, DisplayCurrency.EUR)
        where, args = service._filters(conn, SearchParams(), date(2026, 8, 16), None, display)
        shown = service._SHOWN.format(where=where)
        rows = conn.execute(f"EXPLAIN WITH {shown} SELECT id FROM shown", args).fetchall()
    plan = "\n".join(row["QUERY PLAN"] for row in rows)
    assert "Anti Join" in plan
    assert "SubPlan" not in plan


def test_filter_koji_iskljuci_prevoz_ostavlja_smestaj(client: TestClient, catalog: str) -> None:
    """Verzija sa busom je polupansion, verzija bez prevoza nije."""
    _ingest(client, "oktopod-grcka", [_bus("Bus druge agencije", date(2026, 9, 7))], catalog)
    with _db() as conn:
        conn.execute(
            "UPDATE departure SET board_type = 'HB' "
            "WHERE offer_id IN (SELECT id FROM offer WHERE title = %s AND is_active)",
            (RIDOS_BUS,),
        )

    def found(**params: object) -> list[str]:
        return _titles(_search(client, destinationSlug="sitonija", adults=4, **params))

    assert found() == [RIDOS_BUS]
    assert found(boardType="HB") == [RIDOS_BUS]
    assert found(boardType="RO") == [RIDOS_OWN]
    assert found(transportType="OWN") == [RIDOS_OWN]
    assert found(transportType="BUS") == [RIDOS_BUS]
    (option,) = _ridos_own(client, boardType="RO")["transportOptions"]
    assert option["title"] == "Bus druge agencije"


@pytest.mark.usefixtures("catalog")
def test_ponuda_samo_smestaja_je_bez_prevoza(client: TestClient) -> None:
    """`ACCOMMODATION` je bez prevoza i kad izvor uz termin upiše neki prevoz."""
    with _db() as conn:
        conn.execute("UPDATE offer SET product_kind = 'ACCOMMODATION' WHERE title = %s", (PENNY,))
    (card,) = _search(client, destinationSlug="hanioti", transportMode="OWN")["data"]
    assert (card["title"], card["transportIncluded"]) == (PENNY, False)


@pytest.mark.usefixtures("catalog")
def test_tip_prevoza_ostaje_dodatni_filter(client: TestClient) -> None:
    def found(**params: object) -> set[str]:
        return set(_titles(_search(client, destinationSlug="halkidiki", adults=4, **params)))

    assert found(transportMode="AGENCY", transportType="BUS") == {PENNY, RIDOS_BUS}
    assert found(transportMode="OWN", transportType="BUS") == set()


# --------------------------------------------------------------------------- redosled i strane


@pytest.mark.usefixtures("catalog")
def test_podrazumevano_po_ceni_rastuce(client: TestClient) -> None:
    body = _search(client)
    prices = [(c["title"], c["price"]["totalAmount"]) for c in body["data"]]
    assert prices[:2] == [(PENNY, "320.00"), (ANDREW_OWN, "718.00")]
    assert set(prices[2:]) == {(ANDREW_PLANE, "1350.00"), (ZAHARULA_PLANE, "1350.00")}
    assert (body["total"], body["unpricedOffers"]) == (4, 4)
    ids = [c["offerId"] for c in body["data"][2:]]
    assert ids == sorted(ids)  # ista cena: redosled po id-ju

    descending = _search(client, sortDir="DESC")["data"]
    assert [c["price"]["totalAmount"] for c in descending] == [
        "1350.00",
        "1350.00",
        "718.00",
        "320.00",
    ]


@pytest.mark.usefixtures("catalog")
def test_po_datumu_prikazuje_prvi_odnosno_poslednji_termin(client: TestClient) -> None:
    def penny(direction: str) -> tuple[int, str, str]:
        cards = _search(client, sortBy="DATE", sortDir=direction)["data"]
        dates = [c["departure"]["startDate"] for c in cards]
        assert dates == sorted(dates, reverse=direction == "DESC")
        position = [c["title"] for c in cards].index(PENNY)
        return position, dates[position], cards[position]["price"]["totalAmount"]

    assert penny("ASC") == (3, "2026-08-28", "660.00")
    assert penny("DESC") == (0, "2027-06-08", "390.00")


@pytest.mark.usefixtures("catalog")
def test_po_nocenjima_i_po_azuriranju(client: TestClient) -> None:
    nights = [c["departure"]["nights"] for c in _search(client, sortBy="NIGHTS")["data"]]
    assert nights == [7, 10, 11, 11]

    with _db() as conn:
        conn.execute(
            "UPDATE offer SET last_seen_at = now() - interval '1 hour' WHERE title = %s", (PENNY,)
        )
    assert _titles(_search(client, sortBy="UPDATED"))[0] == PENNY
    assert _titles(_search(client, sortBy="UPDATED", sortDir="DESC"))[-1] == PENNY


@pytest.mark.usefixtures("catalog")
def test_strane(client: TestClient) -> None:
    everything = [c["offerId"] for c in _search(client)["data"]]
    paged = []
    for page, has_next in ((1, True), (2, True), (3, True), (4, False)):
        body = _search(client, page=page, pageSize=1)
        assert (body["total"], body["totalPages"], body["hasNext"]) == (4, 4, has_next)
        paged += [c["offerId"] for c in body["data"]]
    assert paged == everything

    beyond = _search(client, page=9, pageSize=3)
    assert (beyond["data"], beyond["total"], beyond["totalPages"]) == ([], 4, 2)
    assert beyond["hasNext"] is False


# --------------------------------------------------------------------------- neispravan ulaz


@pytest.mark.parametrize(
    "params",
    [
        {"page_size": "10"},
        {"sortBy": "PRICE; DROP TABLE offer"},
        {"sortBy": "total_rsd"},
        {"sortDir": "UP"},
        {"pageSize": "101"},
        {"pageSize": "0"},
        {"page": "0"},
        {"page": "99999999999999999999"},
        {"adults": "0"},
        {"adults": "9"},
        {"transportType": "ROCKET"},
        {"transportMode": "BUS"},
        {"dateFrom": "juli"},
        {"dateFrom": "2027-06-02", "dateTo": "2027-06-01"},
        {"destinationId": "1", "destinationSlug": "grcka"},
        {"priceMin": "-1"},
        {"priceMax": "NaN"},
        {"priceMax": "100.001"},
        {"priceMin": "200", "priceMax": "100"},
        {"nightsMin": "0"},
        {"nightsMax": "366"},
        {"nightsMin": "8", "nightsMax": "7"},
        {"destinationId": "99999999999999999999"},
        {"destinationSlug": "gr\x00cka"},
        {"currency": "USD"},
        {"currency": "eur"},
        {"childAges": "18"},
        {"childAges": "-1"},
        {"childAges": "pet"},
        {"childAges": ["1", "2", "3", "4", "5"]},
        {"rooms": "0"},
        {"rooms": "7"},
        {"adults": "2", "rooms": "3"},
    ],
)
def test_neispravan_ulaz_je_422(client: TestClient, params: dict[str, str]) -> None:
    response = client.get("/api/search", params=params)
    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"


def test_podesavanja_strane() -> None:
    from travelapi.config import Settings

    fields = Settings.model_fields
    assert fields["search_default_page_size"].default == 20
    assert fields["search_max_page_size"].default == 100


@pytest.mark.usefixtures("catalog")
def test_rok_solvera_obuhvata_citanje_cena(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sporo čitanje cena troši isti rok kao solver (bezbednost-v2 A2): posle njega je 422."""
    import time

    from travelapi.config import settings
    from travelapi.search import service

    read = service.price_options

    def slow(*args: Any) -> Any:
        time.sleep(0.2)
        return read(*args)

    monkeypatch.setattr(settings, "search_party_max_solver_seconds", 0.1)
    monkeypatch.setattr(service, "price_options", slow)
    response = client.get("/api/search", params={"childAges": 8, "adults": 2})
    assert response.status_code == 422, response.text[:300]
    assert response.json()["code"] == "search_too_broad"


@pytest.mark.usefixtures("catalog")
def test_presiroka_pretraga_se_ne_racuna_ponovo(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Isti preširok upit drugi put dobija 422 iz keša, bez nove pretrage (bezbednost-v2 A2)."""
    from travelapi.config import settings
    from travelapi.response_cache import cache
    from travelapi.search import service

    monkeypatch.setattr(settings, "response_cache_seconds", 1500)
    monkeypatch.setattr(settings, "response_cache_check_seconds", 0)
    monkeypatch.setattr(settings, "search_party_max_candidates", 1)
    cache.clear()
    calls: list[object] = []
    search = service.search

    def counted(*args: Any) -> Any:
        calls.append(args)
        return search(*args)

    monkeypatch.setattr(service, "search", counted)
    try:
        for _ in range(2):
            response = client.get("/api/search", params={"childAges": 7, "adults": 2})
            assert response.status_code == 422
            assert response.json()["code"] == "search_too_broad"
            assert "cache-control" not in response.headers
        assert len(calls) == 1
    finally:
        cache.clear()
