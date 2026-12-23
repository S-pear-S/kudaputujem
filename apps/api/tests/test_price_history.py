"""Istorija cena (`docs/design/istorija-cena-v1.md`): red nastaje samo kad se cena promeni."""

from __future__ import annotations

import os
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, LiteralString

import psycopg
import pytest
from fastapi.testclient import TestClient
from travelcore.enums import PriceSlot, ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "soleazur-grcka"
_JULY = date(2098, 7, 1)
_AUGUST = date(2098, 8, 1)


@pytest.fixture
def client() -> TestClient:
    from travelapi.app import app
    from travelapi.config import settings

    # `force` traži i ADMIN ključ (bezbednost-v2 B2); ovi testovi rade kao operater.
    headers = {"X-Api-Key": settings.ingest_api_key, "X-Admin-Key": settings.admin_api_key}
    return TestClient(app, headers=headers)


def _price(amount: str, room: str = "1/2", **fields: Any) -> PriceIn:
    return PriceIn(room_code=room, capacity_adults=2, amount=Decimal(amount), **fields)


def _offer(
    departures: dict[date, list[PriceIn]], title: str = "Istorija cena", number: int = 1
) -> OfferIn:
    return OfferIn(
        source_slug=_SLUG,
        external_id=f"istorija-cena-{number}",
        product_kind=ProductKind.PACKAGE,
        title=title,
        url=f"https://soleazur.rs/istorija-cena/{number}",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name=f"Probna istorija cena {number}"),
        transport_type=TransportType.OWN,
        departures=[
            DepartureIn(
                start_date=start,
                end_date=start + timedelta(days=10),
                transport_type=TransportType.OWN,
                prices=prices,
            )
            for start, prices in departures.items()
        ],
    )


def _round(client: TestClient, *offers: OfferIn, failed: int = 0, **finish: Any) -> None:
    """Ceo krug: početak, upis i kraj, koji gasi ponude koje nisu viđene."""
    run_id = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=list(offers))
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == failed, result.text
    body = {"status": "OK", "items_found": len(offers), "force": True, **finish}
    assert client.post(f"/internal/runs/{run_id}/finish", json=body).status_code == 200


def _history(number: int = 1) -> list[dict[str, Any]]:
    from travelapi import db

    with db.transaction() as conn:
        return conn.execute(
            """
            SELECT h.*, d.start_date FROM price_history h
            JOIN departure d ON d.id = h.departure_id JOIN offer o ON o.id = d.offer_id
            WHERE o.external_id = %(id)s ORDER BY h.id
            """,
            {"id": f"istorija-cena-{number}"},
        ).fetchall()


def _amounts() -> list[tuple[str, bool]]:
    """Iznos i da li još važi, redom kojim su zapisani."""
    return [(str(row["amount"]), row["valid_to"] is None) for row in _history()]


def test_prva_cena_se_belezi(client: TestClient) -> None:
    _round(client, _offer({_JULY: [_price("100")]}))
    [row] = _history()
    assert (row["room_code"], row["slot"], row["currency"]) == ("1/2", "ADULT", "EUR")
    assert (str(row["amount"]), row["valid_to"]) == ("100.00", None)


def test_ista_cena_ne_pravi_nijedan_red(client: TestClient) -> None:
    offer = _offer({_JULY: [_price("100"), _price("100")]})  # i kad je agencija ponovi u tabeli
    _round(client, offer)
    before = _history()
    _round(client, offer)
    # Ponuda se promenila, cena nije: termin se tada ponovo upisuje.
    _round(client, _offer({_JULY: [_price("100", notes="uslovan period")]}, title="Drugi naslov"))
    assert len(before) == 1
    assert _history() == before


def test_promena_cene_pravi_jedan_red(client: TestClient) -> None:
    other = [_price("300", "1/3")]
    _round(client, _offer({_JULY: [_price("100"), *other], _AUGUST: other}))
    _round(client, _offer({_JULY: [_price("90"), *other], _AUGUST: other}))

    rows = [row for row in _history() if row["room_code"] == "1/2"]
    assert len(_history()) == 4  # tri početne cene i jedna promena
    assert [str(row["amount"]) for row in rows] == ["100.00", "90.00"]
    assert rows[0]["valid_to"] == rows[1]["valid_from"]  # bez rupe i bez preklapanja
    assert rows[1]["valid_to"] is None


def test_vracena_stara_cena_je_nov_red(client: TestClient) -> None:
    for amount in ("100", "90", "100"):
        _round(client, _offer({_JULY: [_price(amount)]}))
    assert _amounts() == [("100.00", False), ("90.00", False), ("100.00", True)]


def test_sobe_sa_istom_oznakom_se_ne_mesaju(client: TestClient) -> None:
    """Sole Azur: dva različita studija imaju istu oznaku `1/2`."""
    yard, floor = {"room_name": "Studio 1/2 dvorište"}, {"room_name": "Studio 1/2 sprat"}
    _round(client, _offer({_JULY: [_price("100", **yard), _price("120", **floor)]}))
    _round(client, _offer({_JULY: [_price("120", **yard), _price("100", **floor)]}))
    assert [row["valid_to"] is None for row in _history()] == [False, False, True, True]


def test_nestala_soba_i_termin_zatvaraju_red(client: TestClient) -> None:
    child = _price("50", slot=PriceSlot.CHILD, child_age_from=2, child_age_to=11)
    _round(client, _offer({_JULY: [_price("100"), child], _AUGUST: [_price("200")]}))
    _round(client, _offer({_JULY: [_price("100")]}))
    assert sorted(_amounts()) == [("100.00", True), ("200.00", False), ("50.00", False)]


def test_nestala_ponuda_zatvara_red_a_povratak_otvara_nov(client: TestClient) -> None:
    offer, other = _offer({_JULY: [_price("100")]}), _offer({_JULY: [_price("70")]}, number=2)
    _round(client, offer, other)
    _round(client, other)
    assert _amounts() == [("100.00", False)]
    _round(client, offer, other)  # isti sadržaj, dakle grana "nije se promenila"
    assert _amounts() == [("100.00", False), ("100.00", True)]
    assert len(_history(2)) == 1


def test_neuspeo_krug_ne_zatvara_nista(client: TestClient) -> None:
    offer, other = _offer({_JULY: [_price("100")]}), _offer({_JULY: [_price("70")]}, number=2)
    _round(client, offer, other)
    _round(client, other, status="FAILED")
    _round(client, other, failed_pages=[offer.url])
    assert _amounts() == [("100.00", True)]


def test_odbijena_ponuda_ne_ostavlja_istoriju(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ista transakcija: kad upis padne posle beleženja, nema ni istorije."""
    from travelapi.ingest import writer

    _round(client, _offer({_JULY: [_price("100")]}))

    def broken(*_: object) -> None:
        raise ValueError("proba")

    monkeypatch.setattr(writer, "rebuild_offer", broken)
    _round(client, _offer({_JULY: [_price("90")]}), failed=1, status="FAILED")
    assert _amounts() == [("100.00", True)]


@pytest.mark.parametrize(
    "query", ["DELETE FROM price_history", "UPDATE price_history SET amount = 1"]
)
def test_api_ne_moze_da_prepravi_istoriju(query: LiteralString) -> None:
    from travelapi import db

    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction() as conn:
        conn.execute(query)
        conn.rollback()
