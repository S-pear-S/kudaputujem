"""CHECK ograničenja nad cenama i terminima (`docs/design/search-v2.md`, odeljak 7).

Svaki slučaj uzima ispravan red upisan kroz ingest, menja samo navedena polja i pokušava da ga
upiše kao nov. Neispravan mora da odbije baš ono ograničenje koje ga čuva.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from travelcore.enums import (
    BoardType,
    FxSource,
    Payable,
    PriceSlot,
    PricingBasis,
    ProductKind,
    SurchargeCode,
    SurchargeKind,
    SurchargeUnit,
    TransportType,
)
from travelcore.models import AccommodationIn, DepartureIn, OfferIn, PriceIn, SurchargeIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = [
    pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL"),
    pytest.mark.database_ingest,  # kod upisa, zove ga samo /internal (bezbednost-v2 B1)
]

_CHILD = {"slot": "CHILD", "child_age_from": 2, "child_age_to": 11}
_UNIT = {"slot": "UNIT", "pricing_basis": "PER_UNIT_PER_STAY"}
_RSD = {"currency": "RSD", "fx_source": "NONE", "fx_rate": 1, "fx_date": None}
_NBS = {"fx_source": "NBS", "fx_date": "2026-12-18"}
_USD = {"surcharge_other": {"USD": {"amount": "3.00", "rate": "100"}}}
_TND = {"surcharge_other": {"TND": {"amount": "3.00", "rate": None}}}
#: Cena je zbir delova: 200 i 6 EUR po 100, i 300 dinara za doplatu u drugoj valuti.
_SUM = {
    "total_amount": 200,
    "surcharge_amount": 6,
    "fx_rate": 100,
    **_USD,
    "surcharge_other_rsd": 300,
    "total_rsd": 20900,
}

_INVALID: list[tuple[str, str, dict[str, Any]]] = [
    ("departure", "dates", {"end_date": "2097-06-30"}),
    ("departure", "nights", {"nights": -1}),
    ("departure", "nights", {"nights": 61}),
    ("departure", "min_price", {"min_price": 0}),
    ("departure", "min_price_rsd", {"min_price_rsd": 0}),
    ("departure", "seats_left", {"seats_left": -1}),
    ("departure", "currency", {"currency": "eur"}),
    ("departure", "currency", {"currency": "E1"}),
    ("departure", "transport_type", {"transport_type": "ROCKET"}),
    ("departure", "board_type", {"board_type": "XX"}),
    ("price_option", "amount", {"amount": 0}),
    ("price_option", "amount", {**_UNIT, "amount": 0}),
    ("price_option", "amount", {"slot": "EXTRA_BED", "amount": 0}),
    ("price_option", "amount", {**_CHILD, "amount": -1}),
    ("price_option", "amount_rsd", {"amount_rsd": 0}),
    ("price_option", "original_amount", {"original_amount": 0}),
    ("price_option", "capacity", {"capacity_adults": 0, "capacity_total": 0}),
    ("price_option", "capacity", {"capacity_extra": -1, "capacity_total": 1}),
    ("price_option", "capacity", {"capacity_total": 3}),
    ("price_option", "min_paying", {"min_paying": 0}),
    ("price_option", "child_age", {**_CHILD, "child_age_from": -1}),
    ("price_option", "child_age", {**_CHILD, "child_age_to": 18}),
    ("price_option", "child_age", {**_CHILD, "child_age_from": 12}),
    ("price_option", "child_age", {"child_age_to": 11}),
    ("price_option", "child_age", {"slot": "EXTRA_BED", "child_age_from": 2}),
    ("price_option", "unit_basis", {"slot": "UNIT"}),
    ("price_option", "unit_basis", {"pricing_basis": "PER_UNIT_PER_NIGHT"}),
    ("price_option", "min_stay_nights", {"min_stay_nights": 0}),
    ("price_option", "currency", {"currency": "eur"}),
    ("price_option", "slot", {"slot": "PET"}),
    ("price_option", "pricing_basis", {"pricing_basis": "PER_WEEK"}),
    ("price_option", "board_type", {"board_type": "XX"}),
    ("departure_price_index", "pax", {"pax": 0}),
    ("departure_price_index", "pax", {"pax": 9}),
    ("departure_price_index", "rooms_used", {"rooms_used": 0}),
    ("departure_price_index", "rooms_used", {"rooms_used": 7}),
    ("departure_price_index", "total_amount", {"total_amount": 0}),
    ("departure_price_index", "total_rsd", {"total_rsd": 0}),
    ("departure_price_index", "per_person_rsd", {"per_person_rsd": 0}),
    ("departure_price_index", "fx_rate", {"fx_rate": 0}),
    ("departure_price_index", "fx_source", {"fx_source": "ECB"}),
    ("departure_price_index", "fx_date", {"fx_source": "NBS"}),
    ("departure_price_index", "fx_date", {"fx_date": "2026-12-18"}),
    ("departure_price_index", "fx_none", {**_RSD, "currency": "EUR"}),
    ("departure_price_index", "fx_none", {**_RSD, "fx_rate": 2}),
    ("departure_price_index", "surcharge_amount", {"surcharge_amount": -1}),
    ("departure_price_index", "surcharge_other", {"surcharge_other": []}),
    ("departure_price_index", "surcharge_other_rsd", {"surcharge_other_rsd": -1}),
    ("departure_price_index", "surcharge_other_rsd", {"surcharge_other_rsd": 300}),
    ("departure_price_index", "surcharge_other_rsd", {**_TND, "surcharge_other_rsd": 300}),
    ("departure_price_index", "surcharge_other_rsd", _USD),
    ("departure_price_index", "surcharges_unknown", _TND),
    ("departure_price_index", "total_rsd_sum", {**_SUM, "total_rsd": 20000}),
    ("departure_price_index", "total_rsd_sum", {**_SUM, "total_rsd": 20600}),
    ("departure_price_index", "total_rsd_sum", {**_SUM, "total_rsd": "20900.01"}),
    ("surcharge", "amount", {"amount": -1}),
    ("surcharge", "amount_currency", {"currency": None}),
    ("surcharge", "kind", {"kind": "MAYBE"}),
    ("surcharge", "unit", {"unit": "PER_DOG"}),
    ("surcharge", "payable", {"payable": "NEVER"}),
    ("surcharge", "code", {"code": "BRIBE"}),
    ("exchange_rate", "rate", {"rate_rsd": 0}),
    ("exchange_rate", "rate", {"rate_rsd": -1}),
]

_VALID: list[tuple[str, dict[str, Any]]] = [
    ("departure", {}),
    ("departure", {"end_date": "2097-07-01", "nights": 0, "min_price": None, "seats_left": 0}),
    ("departure", {"nights": 60, "board_type": None}),
    # Noćni autobus: noć manje nego dana između datuma.
    ("departure", {"nights": 9}),
    ("price_option", {}),
    ("price_option", {**_CHILD, "amount": 0}),
    ("price_option", {"slot": "INFANT", "child_age_from": 0, "child_age_to": 0, "amount": 0}),
    ("price_option", {"slot": "CHILD", "child_age_to": 17}),
    ("price_option", _UNIT),
    # Kod Sole Azura je puna cena ponekad niža od akcijske.
    ("price_option", {"original_amount": 1, "min_stay_nights": 1, "min_paying": 1}),
    ("departure_price_index", {}),
    ("departure_price_index", _NBS),
    (
        "departure_price_index",
        {**_RSD, "total_amount": 200, "surcharge_amount": 0, "total_rsd": 200},
    ),
    ("departure_price_index", _SUM),
    ("departure_price_index", {**_TND, "surcharges_unknown": True}),
    ("surcharge", {"amount": 0}),
    ("surcharge", {"amount": None, "currency": None, "code": None}),
    ("exchange_rate", {}),
]

_ENUMS: list[tuple[str, str, type[StrEnum]]] = [
    ("departure", "transport_type", TransportType),
    ("departure", "board_type", BoardType),
    ("price_option", "slot", PriceSlot),
    ("price_option", "pricing_basis", PricingBasis),
    ("price_option", "board_type", BoardType),
    ("departure_price_index", "fx_source", FxSource),
    ("surcharge", "kind", SurchargeKind),
    ("surcharge", "unit", SurchargeUnit),
    ("surcharge", "payable", Payable),
    ("surcharge", "code", SurchargeCode),
]


@pytest.fixture
def conn() -> Iterator[psycopg.Connection[dict[str, Any]]]:
    """Ispravna ponuda sa jednim terminom. Sve ostalo se na kraju poništava."""
    from travelapi import db
    from travelapi.ingest import writer

    assert DATABASE_URL is not None
    if psycopg.conninfo.conninfo_to_dict(DATABASE_URL).get("dbname") != "kudaputujem_test":
        pytest.skip("upisuje ponude, radi samo u bazi kudaputujem_test")
    with db.transaction() as source_conn:
        source = source_conn.execute("SELECT id, agency_id FROM source LIMIT 1").fetchone()
    assert source is not None
    offer = OfferIn(
        source_slug="proba",
        external_id="ogranicenja",
        product_kind=ProductKind.PACKAGE,
        title="Proba ograničenja",
        url="https://example.com/proba",
        accommodation=AccommodationIn(name="Proba ograničenja"),
        surcharges=[
            SurchargeIn(
                name="Taksa",
                kind=SurchargeKind.MANDATORY,
                unit=SurchargeUnit.PER_PERSON,
                amount=Decimal("1"),
                payable=Payable.IN_ADVANCE,
            )
        ],
        departures=[
            DepartureIn(
                start_date=date(2097, 7, 1),
                end_date=date(2097, 7, 11),
                prices=[PriceIn(room_code="1/2", amount=Decimal("100"))],
            )
        ],
    )
    writer.write(offer, source["id"], source["agency_id"])
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as connection:
        yield connection
        connection.rollback()


def _insert(conn: psycopg.Connection[dict[str, Any]], table: str, changes: dict[str, Any]) -> None:
    if table == "exchange_rate":
        base: sql.Composable = sql.SQL("(SELECT NULL::exchange_rate AS r)")
        row: dict[str, Any] = {
            "rate_date": "1999-01-01",
            "currency": "EUR",
            "rate_rsd": 117.2,
            "source": "NBS",
            "created_at": "2026-12-18T00:00:00Z",
        }
    else:
        base = sql.SQL(
            "(SELECT t AS r FROM {} t WHERE offer_id ="
            " (SELECT id FROM offer WHERE external_id = 'ogranicenja') LIMIT 1)"
        ).format(sql.Identifier(table))
        # Nov ključ, da red ne padne na jedinstvenosti.
        row = {"pax": 1} if table == "departure_price_index" else {"id": -1}
        if table == "departure":
            row["departure_place_raw"] = "Drugi polazak"
    conn.execute(
        sql.SQL("INSERT INTO {t} SELECT (jsonb_populate_record(b.r, %s)).* FROM {b} b").format(
            t=sql.Identifier(table), b=base
        ),
        (Jsonb({**row, **changes}),),
    )


@pytest.mark.parametrize(("table", "name", "changes"), _INVALID)
def test_neispravan_red_se_odbija(
    conn: psycopg.Connection[dict[str, Any]], table: str, name: str, changes: dict[str, Any]
) -> None:
    with pytest.raises(psycopg.errors.CheckViolation) as error:
        _insert(conn, table, changes)
    assert error.value.diag.constraint_name == f"{table}_{name}_check"


@pytest.mark.parametrize(("table", "changes"), _VALID)
def test_ispravan_red_prolazi(
    conn: psycopg.Connection[dict[str, Any]], table: str, changes: dict[str, Any]
) -> None:
    _insert(conn, table, changes)


@pytest.mark.parametrize(("table", "column", "enum"), _ENUMS)
def test_enum_i_check_imaju_iste_vrednosti(
    conn: psycopg.Connection[dict[str, Any]], table: str, column: str, enum: type[StrEnum]
) -> None:
    row = conn.execute(
        "SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint WHERE conname = %s",
        (f"{table}_{column}_check",),
    ).fetchone()
    assert row is not None
    assert set(re.findall(r"'(\w+)'", row["def"])) == {member.value for member in enum}


def test_svako_ogranicenje_ima_test(conn: psycopg.Connection[dict[str, Any]]) -> None:
    rows = conn.execute(
        "SELECT conname, convalidated FROM pg_constraint"
        " WHERE contype = 'c' AND conrelid = ANY(%s::regclass[])",
        (sorted({table for table, _, _ in _INVALID}),),
    ).fetchall()
    assert {row["conname"] for row in rows} == {f"{t}_{name}_check" for t, name, _ in _INVALID}
    assert all(row["convalidated"] for row in rows)
