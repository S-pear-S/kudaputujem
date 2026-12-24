"""Istekle i popunjene ponude u `GET /api/search` (docs/decisions/0006, tačka 5)."""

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
from travelcore.enums import PriceSlot, ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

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


def _departure(start: date = _FIRST, price: int | None = 100, **fields: Any) -> DepartureIn:
    prices = [] if price is None else [PriceIn(room_code="1/2", amount=Decimal(price))]
    values: dict[str, Any] = {
        "start_date": start,
        "end_date": start + timedelta(days=10),
        "transport_type": TransportType.BUS,
        "prices": prices,
    }
    return DepartureIn(**{**values, **fields})


def _ingest(
    client: TestClient, name: str, *departures: DepartureIn, slug: str = _SLUG, **fields: Any
) -> None:
    values: dict[str, Any] = {
        "product_kind": ProductKind.PACKAGE,
        "accommodation": AccommodationIn(name=f"Vila {name}"),
        "destination_raw": "Hanioti",
    }
    offer = OfferIn(
        source_slug=slug,
        external_id=f"neaktivne-{name}",
        title=name,
        url=f"https://{slug.split('-')[0]}.rs/ponuda",
        transport_type=TransportType.BUS,
        departures=list(departures),
        **{**values, **fields},
    )
    run_id = client.post("/internal/runs", json={"source_slug": slug}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=slug, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text


def _execute(query: str, **args: Any) -> None:
    """Priprema testa radi pod vlasnikom baze: API nema sva ova prava."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        conn.execute(query, args)


def _set_age(name: str, column: str, days: int) -> None:
    assert column in ("gone_at", "sold_out_at")
    _execute(
        f"UPDATE departure SET {column} = now() - make_interval(days => %(days)s, mins => 5)"
        " WHERE offer_id = (SELECT id FROM offer WHERE title = %(name)s)",
        days=days,
        name=name,
    )


def _disappear(name: str, days: int = 0) -> None:
    """Kao kad uspešan krug više ne vidi ponudu."""
    _execute("UPDATE offer SET is_active = FALSE WHERE title = %(name)s", name=name)
    _set_age(name, "gone_at", days)


def _search(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/api/search", params={"destinationSlug": "hanioti", **params})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _rows(body: dict[str, Any]) -> list[tuple[str, str]]:
    return [(card["title"], card["state"]) for card in body["data"]]


def test_iza_aktivnih_su_sa_poslednjom_cenom_i_ne_ulaze_u_zbir(client: TestClient) -> None:
    _ingest(client, "Nestala", _departure(price=10))
    _ingest(client, "Popunjena", _departure(price=20, is_available=False))
    _ingest(client, "Skupa", _departure(price=900))
    _ingest(client, "Jeftina", _departure(price=300))
    _disappear("Nestala")

    body = _search(client)
    assert _rows(body) == [
        ("Jeftina", "ACTIVE"),
        ("Skupa", "ACTIVE"),
        ("Nestala", "EXPIRED"),
        ("Popunjena", "SOLD_OUT"),
    ]
    assert body["data"][2]["price"]["totalAmount"] == "20.00"
    assert (body["total"], body["unavailableOffers"], body["unpricedOffers"]) == (2, 2, 0)

    for sort_by in ("PRICE", "DATE", "NIGHTS", "UPDATED"):
        states = [s for _, s in _rows(_search(client, sortBy=sort_by, sortDir="DESC"))]
        assert states[:2] == ["ACTIVE", "ACTIVE"], sort_by


def test_strane_broje_i_neaktivne(client: TestClient) -> None:
    _ingest(client, "Nestala", _departure(price=10))
    _ingest(client, "Aktivna", _departure())
    _disappear("Nestala")

    first = _search(client, pageSize=1)
    second = _search(client, pageSize=1, page=2)
    assert (_rows(first), _rows(second)) == ([("Aktivna", "ACTIVE")], [("Nestala", "EXPIRED")])
    assert (first["total"], first["totalPages"], first["hasNext"]) == (1, 2, True)
    assert (second["total"], second["totalPages"], second["hasNext"]) == (1, 2, False)


def test_nestala_stoji_sedam_dana(client: TestClient) -> None:
    _ingest(client, "Nestala", _departure())
    _disappear("Nestala", days=6)
    assert _rows(_search(client)) == [("Nestala", "EXPIRED")]
    _disappear("Nestala", days=7)
    body = _search(client)
    assert (body["data"], body["unavailableOffers"], body["totalPages"]) == ([], 0, 0)


def test_popunjena_stoji_trideset_dana_i_kad_je_sklonjena_sa_sajta(client: TestClient) -> None:
    _ingest(client, "Popunjena", _departure(is_available=False))
    _disappear("Popunjena", days=20)
    _set_age("Popunjena", "sold_out_at", 29)
    assert _rows(_search(client)) == [("Popunjena", "SOLD_OUT")]
    _set_age("Popunjena", "sold_out_at", 30)
    assert _rows(_search(client)) == []


def test_prosla_stoji_sedam_dana_od_polaska(client: TestClient) -> None:
    _ingest(client, "Prosla", _departure())
    _today["value"] = _FIRST
    assert _rows(_search(client)) == [("Prosla", "ACTIVE")]
    _today["value"] = _FIRST + timedelta(days=7)
    assert _rows(_search(client)) == [("Prosla", "EXPIRED")]
    _today["value"] = _FIRST + timedelta(days=8)
    assert _rows(_search(client)) == []


def test_rokovi_su_u_podesavanjima(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi.config import settings

    _ingest(client, "Nestala", _departure())
    _ingest(client, "Popunjena", _departure(is_available=False))
    _disappear("Nestala", days=2)
    _set_age("Popunjena", "sold_out_at", 2)
    assert len(_rows(_search(client))) == 2
    monkeypatch.setattr(settings, "expired_shown_days", 2)
    assert _rows(_search(client)) == [("Popunjena", "SOLD_OUT")]
    monkeypatch.setattr(settings, "sold_out_shown_days", 2)
    assert _rows(_search(client)) == []


def test_ponuda_sa_aktivnim_terminom_je_aktivna(client: TestClient) -> None:
    """Istekao termin je jeftiniji, ali ponudu predstavlja onaj koji može da se kupi."""
    _ingest(
        client, "Ponuda", _departure(price=10, is_available=False), _departure(_SECOND, price=100)
    )
    body = _search(client)
    (card,) = body["data"]
    assert (card["state"], card["departure"]["startDate"]) == ("ACTIVE", "2097-07-11")
    assert (card["matchingDepartures"], body["unavailableOffers"]) == (1, 0)

    # Traži se samo period u kome je popunjena.
    (card,) = _search(client, dateTo="2097-07-05")["data"]
    assert (card["state"], card["departure"]["startDate"]) == ("SOLD_OUT", "2097-07-01")


def test_bez_cene_se_ne_prikazuje_i_ne_broji(client: TestClient) -> None:
    _ingest(client, "Bez cene", _departure(price=None))
    assert _search(client)["unpricedOffers"] == 1
    _disappear("Bez cene")
    body = _search(client)
    assert (body["data"], body["unavailableOffers"], body["unpricedOffers"]) == ([], 0, 0)


def test_filteri_vaze_i_za_neaktivne(client: TestClient) -> None:
    _ingest(client, "Nestala", _departure())
    _disappear("Nestala")
    assert _rows(_search(client, transportType="BUS", dateFrom="2097-07-01")) != []
    assert _rows(_search(client, transportType="PLANE")) == []
    assert _rows(_search(client, dateFrom="2097-07-02")) == []
    assert _rows(_search(client, destinationSlug="kefalonija")) == []


@pytest.mark.parametrize("table", ["source", "agency"])
def test_iskljucen_izvor_ili_agencija_nestaje_odmah(client: TestClient, table: str) -> None:
    _ingest(client, "Nestala", _departure())
    _disappear("Nestala")
    column = {"source": "is_enabled", "agency": "is_active"}[table]
    switch = (
        f"UPDATE {table} SET {column} = %(on)s"
        f" WHERE id = (SELECT {table}_id FROM offer WHERE title = 'Nestala')"
    )
    assert len(_rows(_search(client))) == 1
    try:
        _execute(switch, on=False)
        assert _rows(_search(client)) == []
    finally:
        _execute(switch, on=True)


def test_davno_vidjena_bez_dokaza_da_je_nestala_se_ne_prikazuje(client: TestClient) -> None:
    _ingest(client, "Stara", _departure())
    _execute(
        "UPDATE offer SET last_seen_at = now() - interval '97 hours' WHERE title = 'Stara'"
    )
    body = _search(client)
    assert (body["data"], body["unavailableOffers"]) == ([], 0)


def test_popunjen_prevoz_ne_sklanja_smestaj(client: TestClient) -> None:
    """Verzija sa prevozom sklanja onu bez prevoza samo dok može da se kupi."""
    house = AccommodationIn(name="Vila Ista")
    own = _departure(price=50, transport_type=TransportType.OWN)
    _ingest(client, "Autobusom", _departure(price=100), accommodation=house)
    _ingest(client, "Sopstveni", own, accommodation=house)
    assert _rows(_search(client)) == [("Autobusom", "ACTIVE")]
    # Popunjenost je samo `sold_out_at`; kolone `is_available` vise nema (migracija 0028).
    _set_age("Autobusom", "sold_out_at", 1)
    assert _rows(_search(client)) == [("Sopstveni", "ACTIVE"), ("Autobusom", "SOLD_OUT")]


def test_termin_nema_kolonu_is_available() -> None:
    """Popunjenost se vodi samo kroz `sold_out_at` (funkcije-v1, 1.1), pa druga kolona ne moze
    da joj protivreci."""
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        columns = conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'departure'"
        ).fetchall()
    names = {name for (name,) in columns}
    assert "sold_out_at" in names
    assert "is_available" not in names


def test_ne_kombinuje_se_sa_prevozom_drugih_agencija(client: TestClient) -> None:
    _ingest(client, "Smestaj", _departure(transport_type=TransportType.OWN))
    _ingest(
        client,
        "Autobus",
        _departure(price=30),
        slug="oktopod-grcka",
        product_kind=ProductKind.TRANSPORT,
        accommodation=None,
    )
    (card,) = _search(client)["data"]
    assert len(card["transportOptions"]) == 1
    _disappear("Smestaj")
    (card,) = _search(client)["data"]
    assert (card["state"], card["transportOptions"]) == ("EXPIRED", [])


def test_nestao_prevoz_se_ne_nudi_uz_smestaj(client: TestClient) -> None:
    _ingest(client, "Smestaj", _departure(transport_type=TransportType.OWN))
    _ingest(
        client,
        "Autobus",
        _departure(price=30),
        slug="oktopod-grcka",
        product_kind=ProductKind.TRANSPORT,
        accommodation=None,
    )
    _disappear("Autobus")
    (card,) = _search(client)["data"]
    assert (card["title"], card["transportOptions"]) == ("Smestaj", [])


def test_red_i_stranica_detalja_se_slazu(client: TestClient) -> None:
    _ingest(client, "Nestala", _departure())
    _disappear("Nestala")
    (card,) = _search(client)["data"]
    detail = client.get(f"/api/offers/{card['offerId']}").json()
    (departure,) = detail["departures"]
    assert departure["departureId"] == card["departure"]["departureId"]
    assert (detail["state"], departure["state"]) == (card["state"], card["state"])
    assert departure["estimate"] == card["price"]


@pytest.mark.parametrize("party", [{}, {"childAges": 5}], ids=["odrasli", "sa-decom"])
def test_broj_agencija_je_za_ceo_spisak(client: TestClient, party: dict[str, Any]) -> None:
    """Različite agencije iz celog spiska: na svim stranama i sa isteklim ponudama, a bez onih
    čije ponude nemaju cenu, jer se one ne prikazuju (ADR 0006 tačka 37)."""
    child = PriceIn(
        room_code="1/2",
        capacity_adults=2,
        capacity_extra=1,
        slot=PriceSlot.CHILD,
        child_age_from=2,
        child_age_to=12,
        amount=Decimal(50),
    )

    def departure(price: int) -> DepartureIn:
        adult = PriceIn(room_code="1/2", capacity_extra=1, amount=Decimal(price))
        return _departure(prices=[adult, child])

    _ingest(client, "Prva", departure(100))
    _ingest(client, "Druga", departure(200))
    _ingest(client, "Bez cene", _departure(price=None), slug="oktopod-grcka")
    one = _search(client, **party)
    assert (one["total"], one["unpricedOffers"], one["agencyCount"]) == (2, 1, 1)

    _ingest(client, "Nestala", departure(50), slug="oktopod-grcka")
    _disappear("Nestala")
    for page in (1, 2, 3, 4):
        body = _search(client, pageSize=1, page=page, **party)
        assert (body["total"], body["unavailableOffers"], body["agencyCount"]) == (2, 1, 2), page

    nothing = _search(client, nightsMin=30, **party)
    assert (nothing["data"], nothing["agencyCount"]) == ([], 0)
