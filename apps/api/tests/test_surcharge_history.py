"""Istorija doplata (`docs/design/istorija-cena-v1.md`): red nastaje samo kad se doplata promeni."""

from __future__ import annotations

import os
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, LiteralString

import psycopg
import pytest
from fastapi.testclient import TestClient
from travelcore.enums import Payable, ProductKind, SurchargeKind, SurchargeUnit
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
_JULY = date(2098, 7, 1)
_AUGUST = date(2098, 8, 1)


@pytest.fixture
def client() -> TestClient:
    from travelapi.app import app
    from travelapi.config import settings

    headers = {"X-Api-Key": settings.ingest_api_key, "X-Admin-Key": settings.admin_api_key}
    return TestClient(app, headers=headers)


def _tax(amount: str | None, **changes: Any) -> SurchargeIn:
    values: dict[str, Any] = {
        "name": "Taksa",
        "kind": SurchargeKind.MANDATORY,
        "unit": SurchargeUnit.PER_PERSON,
        "payable": Payable.ON_SITE,
        "amount": None if amount is None else Decimal(amount),
        "currency": "EUR",
    }
    return SurchargeIn(**{**values, **changes})


def _offer(
    *surcharges: SurchargeIn,
    departures: dict[date, list[SurchargeIn]] | None = None,
    title: str = "Istorija doplata",
    number: int = 1,
) -> OfferIn:
    return OfferIn(
        source_slug=_SLUG,
        external_id=f"istorija-doplata-{number}",
        product_kind=ProductKind.PACKAGE,
        title=title,
        url=f"https://soleazur.rs/istorija-doplata/{number}",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name=f"Probna istorija doplata {number}"),
        surcharges=list(surcharges),
        departures=[
            DepartureIn(
                start_date=start,
                end_date=start + timedelta(days=10),
                prices=[PriceIn(room_code="1/2", capacity_adults=2, amount=Decimal(100))],
                surcharges=own,
            )
            for start, own in (departures or {_JULY: []}).items()
        ],
    )


def _round(client: TestClient, *offers: OfferIn, **finish: Any) -> None:
    run_id = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=list(offers))
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text
    body = {"status": "OK", "items_found": len(offers), "force": True, **finish}
    assert client.post(f"/internal/runs/{run_id}/finish", json=body).status_code == 200


def _history(number: int = 1) -> list[dict[str, Any]]:
    from travelapi import db

    with db.transaction() as conn:
        return conn.execute(
            """
            SELECT h.*, d.start_date FROM surcharge_history h JOIN offer o ON o.id = h.offer_id
            LEFT JOIN departure d ON d.id = h.departure_id
            WHERE o.external_id = %(id)s ORDER BY h.id
            """,
            {"id": f"istorija-doplata-{number}"},
        ).fetchall()


def _amounts(number: int = 1) -> list[tuple[str, bool]]:
    """Iznosi i da li još važe, redom kojim su zapisani."""
    return [(str(row["amount"]), row["valid_to"] is None) for row in _history(number)]


def test_prva_doplata_se_belezi(client: TestClient) -> None:
    _round(client, _offer(_tax("2")))
    [row] = _history()
    assert (row["name"], row["kind"], row["unit"]) == ("Taksa", "MANDATORY", "PER_PERSON")
    assert (row["payable"], row["currency"], row["code"]) == ("ON_SITE", "EUR", "OTHER")
    assert (row["departure_id"], row["copies"], row["valid_to"]) == (None, 1, None)


def test_ista_doplata_ne_pravi_nijedan_red(client: TestClient) -> None:
    own = {_JULY: [_tax("3"), _tax(None, name="Gorivo")]}
    offer = _offer(_tax("2"), departures=own)
    _round(client, offer)
    before = _history()
    _round(client, offer)
    # Drugi naslov i druga rečenica uz istu doplatu: doplata je i dalje ista.
    _round(client, _offer(_tax("2", raw_text="po osobi"), departures=own, title="Drugi naslov"))
    assert len(before) == 3
    assert _history() == before


def test_promena_iznosa_zatvara_stari_i_otvara_nov_red(client: TestClient) -> None:
    _round(client, _offer(_tax("2"), _tax("7", name="Osiguranje")))
    _round(client, _offer(_tax("2.5"), _tax("7", name="Osiguranje")))
    first, second = (row for row in _history() if row["name"] == "Taksa")
    assert (str(first["amount"]), str(second["amount"])) == ("2.00", "2.50")
    assert first["valid_to"] == second["valid_from"]
    assert second["valid_to"] is None
    assert len(_history()) == 3


def test_iznos_koji_je_nestao_je_promena(client: TestClient) -> None:
    _round(client, _offer(_tax("2")))
    _round(client, _offer(_tax(None)))
    assert _amounts() == [("2.00", False), ("None", True)]


def test_doplate_razlicite_samo_po_tekstu_se_broje(client: TestClient) -> None:
    _round(client, _offer(_tax("2", raw_text="odlazak"), _tax("2", raw_text="povratak")))
    _round(client, _offer(_tax("2", raw_text="odlazak"), _tax("2", raw_text="odlazak")))
    assert [(r["copies"], r["valid_to"] is None) for r in _history()] == [(2, False), (1, True)]


def test_doplata_nestalog_termina_se_zatvara(client: TestClient) -> None:
    _round(client, _offer(_tax("2"), departures={_JULY: [_tax("3")], _AUGUST: [_tax("4")]}))
    _round(client, _offer(_tax("2"), departures={_JULY: [_tax("3")]}))
    assert sorted(_amounts()) == [("2.00", True), ("3.00", True), ("4.00", False)]
    assert {str(r["amount"]): r["start_date"] for r in _history()} == {
        "2.00": None,
        "3.00": _JULY,
        "4.00": _AUGUST,
    }


def test_nestala_ponuda_zatvara_a_povratak_otvara_nov_red(client: TestClient) -> None:
    offer = _offer(_tax("2"), departures={_JULY: [_tax("3")]})
    other = _offer(_tax("9"), number=2)
    _round(client, offer, other)
    _round(client, other)
    assert sorted(_amounts()) == [("2.00", False), ("3.00", False)]
    _round(client, offer, other)  # isti sadržaj, dakle grana "nije se promenila"
    assert sorted(_amounts()) == [
        ("2.00", False), ("2.00", True), ("3.00", False), ("3.00", True),
    ]
    assert _amounts(2) == [("9.00", True)]


def test_neuspeo_krug_ne_zatvara_nista(client: TestClient) -> None:
    offer, other = _offer(_tax("2")), _offer(_tax("9"), number=2)
    _round(client, offer, other)
    _round(client, other, status="FAILED")
    _round(client, other, failed_pages=[offer.url])
    assert _amounts() == [("2.00", True)]


@pytest.mark.database_ingest
@pytest.mark.parametrize(
    "query", ["DELETE FROM surcharge_history", "UPDATE surcharge_history SET amount = 1"]
)
def test_upis_ne_moze_da_prepravi_istoriju(query: LiteralString) -> None:
    from travelapi import db

    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction() as conn:
        conn.execute(query)
        conn.rollback()
