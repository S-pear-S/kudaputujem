"""Sastav sa decom i brojem soba na detaljima ponude i u poređenju (search-v2, zadatak 089).

Cena dolazi iz solvera, kao u pretrazi; bez dece i soba odgovor je isti kao do sada.
Soba 1/2+1: odrasli 100 EUR, dete 2-11 na pomoćnom ležaju 40 EUR.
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

_MINE = "soleazur-grcka"
_OTHER = "oktopod-grcka"
_TODAY = date(2097, 1, 1)
_START = date(2097, 7, 1)
_RULES = "SELECT slug, child_age_on FROM source WHERE slug IN (%(a)s, %(b)s)"


def _execute(query: str, **args: Any) -> list[dict[str, Any]]:
    """Pravilo izvora menja samo vlasnik baze, pa i test."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query, args)
        return cursor.fetchall() if cursor.description else []


def _age_on(slug: str, on: str) -> None:
    verdict = "NOT_STATED" if on == "DEPARTURE" else "STATED"
    _execute(
        "UPDATE source SET child_age_on = %(on)s, child_age_verdict = %(verdict)s"
        " WHERE slug = %(slug)s",
        on=on,
        verdict=verdict,
        slug=slug,
    )


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.search.router import today_in_belgrade

    before = _execute(_RULES, a=_MINE, b=_OTHER)
    app.dependency_overrides[today_in_belgrade] = lambda: _TODAY
    yield TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})
    app.dependency_overrides.clear()
    for row in before:
        _age_on(row["slug"], row["child_age_on"])


def _rooms(adult: int = 100, child: int = 40) -> list[PriceIn]:
    room: dict[str, Any] = {"room_code": "1/2+1", "capacity_adults": 2, "capacity_extra": 1}
    return [
        PriceIn(**room, amount=Decimal(adult)),
        PriceIn(
            **room,
            slot=PriceSlot.CHILD,
            child_age_from=2,
            child_age_to=11,
            amount=Decimal(child),
        ),
    ]


def _ingest(
    client: TestClient,
    slug: str,
    title: str,
    prices: list[PriceIn],
    *,
    kind: ProductKind = ProductKind.PACKAGE,
    start: date = _START,
) -> int:
    transport = kind is not ProductKind.ACCOMMODATION
    offer = OfferIn(
        source_slug=slug,
        external_id=f"sastav-{title}",
        product_kind=kind,
        title=title,
        url=f"https://{slug.split('-')[0]}.rs/{title.lower().replace(' ', '-')}",
        destination_raw="Hanioti",
        accommodation=(
            None
            if kind is ProductKind.TRANSPORT
            else AccommodationIn(name="Vila Sastav Plava", kind=AccommodationKind.VILLA)
        ),
        transport_type=TransportType.BUS if transport else TransportType.OWN,
        departures=[
            DepartureIn(
                start_date=start,
                end_date=start + timedelta(days=10),
                transport_type=TransportType.BUS if transport else TransportType.OWN,
                prices=prices,
            )
        ],
    )
    run_id = client.post("/internal/runs", json={"source_slug": slug}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=slug, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text
    (row,) = _execute("SELECT id FROM offer WHERE title = %(t)s", t=title)
    offer_id: int = row["id"]
    return offer_id


def _detail(client: TestClient, offer_id: int, **params: Any) -> dict[str, Any]:
    response = client.get(f"/api/offers/{offer_id}", params=params)
    assert response.status_code == 200, response.text
    detail: dict[str, Any] = response.json()
    return detail


def _estimate(client: TestClient, offer_id: int, **params: Any) -> Any:
    (departure,) = _detail(client, offer_id, **params)["departures"]
    return departure["estimate"]


def test_cena_sa_detetom_je_iz_cenovnika_agencije(client: TestClient) -> None:
    _age_on(_MINE, "DEPARTURE")
    offer_id = _ingest(client, _MINE, "Vila Sastav", _rooms())
    estimate = _estimate(client, offer_id, childAges=5)
    assert estimate["totalAmount"] == "240.00"
    # Prosek deli i sa detetom (search-v2, 5.2).
    assert estimate["perPersonAmount"] == "80.00"
    assert (estimate["adults"], estimate["childAges"]) == (2, [5])
    assert estimate["childPricing"] == "PRICE_LIST"
    assert estimate["childAgeOn"] == "DEPARTURE"
    assert estimate["rooms"] == [{"roomCode": "1/2+1", "roomName": None, "count": 1}]
    # Bez dece ista cena kao do sada, iz indeksa.
    adults = _estimate(client, offer_id)
    assert (adults["totalAmount"], adults["childPricing"], adults["childAgeOn"]) == (
        "200.00",
        None,
        None,
    )


def test_izvor_sa_danom_povratka_racuna_dete_na_granici_kao_starije(client: TestClient) -> None:
    offer_id = _ingest(client, _MINE, "Vila Sastav", _rooms())
    _age_on(_MINE, "RETURN")
    estimate = _estimate(client, offer_id, childAges=11)
    assert (estimate["totalAmount"], estimate["childPricing"]) == ("300.00", "AS_ADULT")
    assert estimate["childAgeOn"] == "RETURN"


def test_sastav_koji_ne_staje_nema_procenu(client: TestClient) -> None:
    offer_id = _ingest(client, _MINE, "Vila Sastav", _rooms())
    # U dve sobe staju dva odrasla i dvoje dece, svako dete na osnovnom ležaju po ceni odraslog.
    assert _estimate(client, offer_id, childAges=[5, 6])["totalAmount"] == "400.00"
    assert _estimate(client, offer_id, childAges=[5, 6], rooms=1) is None
    assert _estimate(client, offer_id, adults=4, rooms=1) is None


def test_poredjenje_ima_istu_cenu_sa_detetom_kao_detalji(client: TestClient) -> None:
    _age_on(_MINE, "DEPARTURE")
    offer_id = _ingest(client, _MINE, "Vila Sastav", _rooms())
    response = client.get("/api/compare", params={"ids": str(offer_id), "childAges": 5})
    assert response.status_code == 200, response.text
    (item,) = response.json()["data"]
    assert item["offer"]["departure"]["estimate"] == _estimate(client, offer_id, childAges=5)


def test_isti_smestaj_kod_druge_agencije_po_istom_sastavu(client: TestClient) -> None:
    _age_on(_MINE, "DEPARTURE")
    _age_on(_OTHER, "DEPARTURE")
    mine = _ingest(client, _MINE, "Vila Sastav", _rooms())
    # Za odrasle je druga agencija skuplja (220 prema 200), a sa detetom jeftinija (230 prema 240).
    _ingest(client, _OTHER, "Druga Sastav", _rooms(adult=110, child=10))
    same = _detail(client, mine, childAges=5)["sameAccommodation"]
    (other,) = same["offers"]
    assert other["price"]["totalAmount"] == "230.00"
    assert other["price"]["childAges"] == [5]
    assert other["price"]["childPricing"] == "PRICE_LIST"
    assert other["priceDifference"] == "-10.00"
    assert _detail(client, mine)["sameAccommodation"]["offers"][0]["priceDifference"] == "20.00"


def test_prevoz_druge_agencije_placa_svaki_putnik(client: TestClient) -> None:
    mine = _ingest(client, _MINE, "Vila Sastav", _rooms(), kind=ProductKind.ACCOMMODATION)
    seat = PriceIn(room_code="sedište", capacity_adults=1, amount=Decimal(60))
    _ingest(client, _OTHER, "Autobus Sastav", [seat], kind=ProductKind.TRANSPORT)
    (departure,) = _detail(client, mine, childAges=5)["departures"]
    (option,) = departure["transportOptions"]
    # Tri sedišta, dete po ceni odraslog (search-v2, odeljak 4).
    assert option["price"]["totalAmount"] == "180.00"
    assert option["price"]["childPricing"] == "AS_ADULT"


def _ingest_weeks(client: TestClient, title: str, child_prices: list[int]) -> int:
    """Ponuda sa jednim terminom nedeljno, po jedna dečja cena za svaki."""
    offer = OfferIn(
        source_slug=_MINE,
        external_id=f"sastav-{title}",
        product_kind=ProductKind.PACKAGE,
        title=title,
        url=f"https://soleazur.rs/{title.lower().replace(' ', '-')}",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name="Vila Sastav Plava", kind=AccommodationKind.VILLA),
        transport_type=TransportType.BUS,
        departures=[
            DepartureIn(
                start_date=_START + timedelta(days=7 * week),
                end_date=_START + timedelta(days=7 * week + 10),
                transport_type=TransportType.BUS,
                prices=_rooms(child=child),
            )
            for week, child in enumerate(child_prices)
        ],
    )
    run_id = client.post("/internal/runs", json={"source_slug": _MINE}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=_MINE, offers=[offer])
    assert (
        client.post("/internal/ingest/offers", json=batch.model_dump(mode="json")).json()["failed"]
        == 0
    )
    (row,) = _execute("SELECT id FROM offer WHERE title = %(t)s", t=title)
    offer_id: int = row["id"]
    return offer_id


def _count_solves(monkeypatch: pytest.MonkeyPatch, pause: float = 0) -> list[object]:
    import time

    from travelapi.search import service

    calls: list[object] = []
    solve = service._solver.solve

    def counted(*args: Any) -> Any:
        calls.append(args)
        time.sleep(pause)
        return solve(*args)

    monkeypatch.setattr(service._solver, "solve", counted)
    return calls


def test_termini_sa_istim_cenama_racunaju_se_jednom(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tri termina sa istim cenovnikom i jedan sa drugim: solver radi dva puta (ZADATAK 106),
    a svaki termin ima svoju cenu, istu kao bez keša."""
    _age_on(_MINE, "DEPARTURE")
    offer_id = _ingest_weeks(client, "Vila Termini", [40, 40, 40, 60])
    calls = _count_solves(monkeypatch)
    departures = _detail(client, offer_id, childAges=5)["departures"]
    totals = [d["estimate"]["totalAmount"] for d in departures]
    assert sorted(totals) == ["240.00", "240.00", "240.00", "260.00"]
    assert len(calls) == 2


def test_posle_roka_solvera_termini_ostaju_bez_procene(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rok solvera na detaljima i u poređenju (ZADATAK 107, PORUKA 087): strana radi dalje, termin
    do koga se nije stiglo nema procenu, a odgovor kaže da procena nije izračunata za sve."""
    from travelapi.config import settings

    _age_on(_MINE, "DEPARTURE")
    offer_id = _ingest_weeks(client, "Vila Rok", [40, 41, 42, 43])
    monkeypatch.setattr(settings, "offer_party_max_solver_seconds", 0.05)
    calls = _count_solves(monkeypatch, pause=0.1)

    detail = _detail(client, offer_id, childAges=5)
    estimates = [d["estimate"] for d in detail["departures"]]
    assert len(calls) == 1
    assert estimates[0]["totalAmount"] == "240.00"
    assert estimates[1:] == [None, None, None]
    assert detail["estimatesIncomplete"] is True

    ids = ",".join(f"{offer_id}-{d['departureId']}" for d in detail["departures"][:2])
    response = client.get("/api/compare", params={"ids": ids, "childAges": 5})
    assert response.status_code == 200, response.text
    compared = response.json()
    assert compared["estimatesIncomplete"] is True
    assert [item["offer"]["departure"]["estimate"] is None for item in compared["data"]] == [
        False,
        True,
    ]

    # Kad solver stigne sve, nema napomene; bez dece solver i ne radi.
    monkeypatch.setattr(settings, "offer_party_max_solver_seconds", 2)
    assert _detail(client, offer_id, childAges=5)["estimatesIncomplete"] is False
    assert _detail(client, offer_id)["estimatesIncomplete"] is False


def test_nepotpuna_procena_se_ne_cuva_u_kesu(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Odgovor sa `estimatesIncomplete` ne ide u keš API-ja ni CDN-a (bezbednost-v2 A3): isti zahtev
    računa ponovo. Potpun odgovor se čuva kao i do sada."""
    from travelapi.config import settings
    from travelapi.response_cache import cache

    monkeypatch.setattr(settings, "response_cache_seconds", 1500)
    monkeypatch.setattr(settings, "response_cache_check_seconds", 0)
    cache.clear()
    _age_on(_MINE, "DEPARTURE")
    offer_id = _ingest_weeks(client, "Vila Kes", [40, 41, 42, 43])
    monkeypatch.setattr(settings, "offer_party_max_solver_seconds", 0.05)
    calls = _count_solves(monkeypatch, pause=0.1)
    try:
        url = f"/api/offers/{offer_id}"
        for expected_calls in (1, 2):
            response = client.get(url, params={"childAges": 5})
            assert response.json()["estimatesIncomplete"] is True
            assert response.headers["Cache-Control"] == "no-store"
            assert response.headers["CDN-Cache-Control"] == "no-store"
            assert len(calls) == expected_calls

        ids = f"{offer_id}-{response.json()['departures'][0]['departureId']}"
        ids += f",{offer_id}-{response.json()['departures'][1]['departureId']}"
        compared = client.get("/api/compare", params={"ids": ids, "childAges": 5})
        assert compared.json()["estimatesIncomplete"] is True
        assert compared.headers["Cache-Control"] == "no-store"

        monkeypatch.setattr(settings, "offer_party_max_solver_seconds", 2)
        calls.clear()
        complete = client.get(url, params={"childAges": 6})
        assert complete.json()["estimatesIncomplete"] is False
        assert complete.headers["Cache-Control"].startswith("public")
        solved = len(calls)
        client.get(url, params={"childAges": 6})
        assert len(calls) == solved
    finally:
        cache.clear()


def test_solver_radi_posle_vracanja_veze(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Detalji i poređenje čitaju cene, vrate vezu u pool, pa tek onda računaju (bezbednost-v2 A1).
    Dok solver radi, nijedna veza iz poola nije zauzeta."""
    from travelapi import db
    from travelapi.search import service

    _age_on(_MINE, "DEPARTURE")
    offer_id = _ingest_weeks(client, "Vila Veza", [40, 60])
    held: list[int] = []
    solve = service._solver.solve

    def watched(*args: Any) -> Any:
        stats = db.get_pool().get_stats()
        held.append(stats["pool_size"] - stats["pool_available"])
        return solve(*args)

    monkeypatch.setattr(service._solver, "solve", watched)
    detail = _detail(client, offer_id, childAges=5)
    assert [d["estimate"]["totalAmount"] for d in detail["departures"]] == ["240.00", "260.00"]
    ids = ",".join(f"{offer_id}-{d['departureId']}" for d in detail["departures"])
    compared = client.get("/api/compare", params={"ids": ids, "childAges": 5}).json()
    assert [item["offer"]["departure"]["estimate"]["totalAmount"] for item in compared["data"]] == [
        "240.00",
        "260.00",
    ]
    assert held
    assert set(held) == {0}
