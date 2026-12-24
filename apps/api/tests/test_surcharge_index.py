"""Obavezne doplate u `departure_price_index` (docs/design/cena-sa-doplatama-v1.md, odeljak 4)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row
from travelcore.enums import (
    Payable,
    PriceSlot,
    PricingBasis,
    ProductKind,
    SurchargeCode,
    SurchargeKind,
    SurchargeUnit,
)
from travelcore.models import AccommodationIn, DepartureIn, OfferIn, PriceIn, SurchargeIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = [
    pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL"),
    pytest.mark.database_ingest,  # kod upisa, zove ga samo /internal (bezbednost-v2 B1)
]
_AS_OWNER = pytest.mark.database_owner

_START = date(2097, 7, 1)
_EUR = Decimal("117.2")  # rezervni kurs iz podešavanja
_NIGHTLY = SurchargeUnit.PER_PERSON_PER_NIGHT
_ROOM_NIGHTLY = SurchargeUnit.PER_UNIT_PER_NIGHT

Row = dict[str, Any]
Save = Callable[..., list[Row]]


def _owner() -> psycopg.Connection[Row]:
    return psycopg.connect(DATABASE_URL or "", row_factory=dict_row)


def _surcharge(amount: str | None, **changes: Any) -> SurchargeIn:
    values: Row = {
        "name": "Taksa",
        "kind": SurchargeKind.MANDATORY,
        "unit": SurchargeUnit.PER_PERSON,
        "payable": Payable.IN_ADVANCE,
        "amount": None if amount is None else Decimal(amount),
        "currency": "EUR",
    }
    return SurchargeIn(**{**values, **changes})


def _room(amount: str = "300", code: str = "1/2") -> PriceIn:
    return PriceIn(room_code=code, capacity_adults=2, amount=Decimal(amount), currency="EUR")


def _unit(code: str, beds: int, amount: str) -> PriceIn:
    return PriceIn(
        room_code=code,
        capacity_adults=beds,
        slot=PriceSlot.UNIT,
        pricing_basis=PricingBasis.PER_UNIT_PER_STAY,
        amount=Decimal(amount),
        currency="EUR",
    )


#: Četvoro: dve sobe po 200 ili apartman za 420.
_TWO_OR_ONE = (_unit("1/2", 2, "200"), _unit("A4", 4, "420"))


@pytest.fixture
def save() -> Iterator[Save]:
    """Upisuje ponudu od 10 noći i vraća njene redove indeksa, po broju odraslih."""
    from travelapi.ingest import writer

    assert DATABASE_URL is not None
    if psycopg.conninfo.conninfo_to_dict(DATABASE_URL).get("dbname") != "kudaputujem_test":
        pytest.skip("upisuje ponude, radi samo u bazi kudaputujem_test")
    prefix = f"doplate-{uuid.uuid4().hex[:8]}"
    with _owner() as conn:
        source = conn.execute("SELECT id, agency_id, slug FROM source LIMIT 1").fetchone()
        assert source is not None
        assert conn.execute("SELECT 1 FROM exchange_rate").fetchone() is None

    def _save(
        *surcharges: SurchargeIn,
        departure: tuple[SurchargeIn, ...] = (),
        prices: tuple[PriceIn, ...] = (_room(),),
        nights: int = 10,
        number: int = 1,
    ) -> list[Row]:
        offer = OfferIn(
            source_slug=source["slug"],
            external_id=f"{prefix}-{number}",
            product_kind=ProductKind.PACKAGE,
            title="Proba doplata",
            url="https://primer.rs/doplate",
            accommodation=AccommodationIn(name="Proba doplata"),
            surcharges=list(surcharges),
            departures=[
                DepartureIn(
                    start_date=_START,
                    end_date=_START + timedelta(days=nights),
                    prices=list(prices),
                    surcharges=list(departure),
                )
            ],
        )
        writer.write(offer, source["id"], source["agency_id"])
        return _rows(number)

    def _rows(number: int = 1) -> list[Row]:
        with _owner() as conn:
            return conn.execute(
                "SELECT i.* FROM departure_price_index i JOIN offer o ON o.id = i.offer_id"
                " WHERE o.external_id = %s ORDER BY pax",
                (f"{prefix}-{number}",),
            ).fetchall()

    _save.rows = _rows  # type: ignore[attr-defined]
    yield _save
    with _owner() as conn:
        conn.execute("DELETE FROM offer WHERE external_id LIKE %s", (f"{prefix}-%",))
        conn.execute("DELETE FROM exchange_rate")


def _row(rows: list[Row], pax: int) -> Row:
    return next(row for row in rows if row["pax"] == pax)


def _add_rate(day: str, currency: str, rate: str) -> None:
    with _owner() as conn:
        conn.execute(
            "INSERT INTO exchange_rate (rate_date, currency, rate_rsd) VALUES (%s, %s, %s)",
            (day, currency, rate),
        )


def test_ukupna_cena_sadrzi_obavezne_doplate(save: Save) -> None:
    """Primer iz dizajna: osnovna 600, avio-takse 100, boravišna 30, ukupno 730."""
    rows = save(
        _surcharge("50", name="Avio-takse"),
        _surcharge(
            "1.5", code=SurchargeCode.TOURIST_TAX, unit=_NIGHTLY, payable=Payable.ON_SITE
        ),
        _surcharge("99", name="Izlet", kind=SurchargeKind.OPTIONAL),
    )
    two = _row(rows, 2)
    assert (two["total_amount"], two["surcharge_amount"]) == (Decimal(600), Decimal(130))
    assert (two["total_rsd"], two["per_person_rsd"]) == (730 * _EUR, 365 * _EUR)
    assert (two["surcharge_other"], two["surcharges_unknown"]) == ({}, False)
    assert _row(rows, 4)["surcharge_amount"] == Decimal(260)


def test_ponuda_bez_doplata_ima_istu_cenu(save: Save) -> None:
    for row in save(_surcharge("9", kind=SurchargeKind.OPTIONAL)):
        assert row["total_rsd"] == row["total_amount"] * _EUR
        assert (row["surcharge_amount"], row["surcharge_other_rsd"]) == (0, 0)
        assert not row["surcharges_unknown"]


def test_doplata_po_sobi_menja_sobe_u_indeksu(save: Save) -> None:
    before = _row(save(prices=_TWO_OR_ONE), 4)
    assert (before["rooms_used"], before["total_amount"]) == (2, Decimal(400))
    after = _row(save(_surcharge("10", unit=_ROOM_NIGHTLY), prices=_TWO_OR_ONE), 4)
    assert (after["rooms_used"], after["total_amount"]) == (1, Decimal(420))
    assert after["surcharge_amount"] == Decimal(100)
    assert after["total_rsd"] == 520 * _EUR


def test_doplata_termina_zamenjuje_doplatu_ponude(save: Save) -> None:
    tax = SurchargeCode.TOURIST_TAX
    rows = save(_surcharge("5", code=tax), departure=(_surcharge("2", code=tax),))
    assert _row(rows, 2)["surcharge_amount"] == Decimal(4)


@pytest.mark.parametrize(
    ("surcharges", "departure", "nights"),
    [
        ((_surcharge(None),), (), 10),
        ((_surcharge("2", unit=_NIGHTLY),), (), 0),
        (
            (_surcharge("29", code=SurchargeCode.FUEL), _surcharge("23", code=SurchargeCode.FUEL)),
            (_surcharge("25", code=SurchargeCode.FUEL),),
            10,
        ),
    ],
    ids=["bez-iznosa", "nula-noci", "nejasna-zamena"],
)
def test_nepoznata_doplata_nosi_oznaku(
    save: Save,
    surcharges: tuple[SurchargeIn, ...],
    departure: tuple[SurchargeIn, ...],
    nights: int,
) -> None:
    rows = save(*surcharges, departure=departure, nights=nights)
    assert rows
    assert all(row["surcharges_unknown"] for row in rows)
    assert all(row["surcharge_other"] == {} for row in rows)


def test_druga_valuta_se_pamti_sa_kursom(save: Save) -> None:
    _add_rate("2026-12-18", "USD", "100.123456")
    two = _row(save(_surcharge("15.01", currency="USD"), _surcharge("5")), 2)
    assert two["surcharge_other"] == {"USD": {"amount": "30.02", "rate": "100.123456"}}
    assert two["surcharge_other_rsd"] == Decimal("30.02") * Decimal("100.123456")
    # 610 EUR = 71492,00, i 30,02 USD = 3005,706...; zaokružuje se samo zbir.
    assert two["total_rsd"] == Decimal("74497.71")
    assert not two["surcharges_unknown"]


@_AS_OWNER
def test_nov_kurs_doplate_ponovo_bira_i_sobe(save: Save) -> None:
    from travelapi.pricing.price_index import apply_latest_rates

    _add_rate("2026-12-18", "USD", "10")
    tax = _surcharge("10", unit=_ROOM_NIGHTLY, currency="USD")
    before = _row(save(tax, prices=_TWO_OR_ONE), 4)
    assert (before["rooms_used"], before["surcharge_other_rsd"]) == (2, Decimal(2000))
    untouched = save(_surcharge("5"), number=2)

    _add_rate("2026-12-19", "USD", "100")
    assert apply_latest_rates() == {"USD": 8}
    after = _row(save.rows(), 4)  # type: ignore[attr-defined]
    # Taksa je sada 85 EUR po sobi, pa je jeftiniji jedan apartman.
    assert (after["rooms_used"], after["surcharge_other_rsd"]) == (1, Decimal(10000))
    assert after["total_rsd"] == 420 * _EUR + 10000
    assert save.rows(2) == untouched  # type: ignore[attr-defined]
    assert apply_latest_rates() == {}


@_AS_OWNER
def test_nov_kurs_cene_racuna_i_doplate(save: Save) -> None:
    from travelapi.pricing.price_index import apply_latest_rates

    save(_surcharge("5"), number=1)
    save(_surcharge("5", currency="USD"), number=2)
    _add_rate("2026-12-19", "EUR", "120")
    assert apply_latest_rates()["EUR"] == 8  # po četiri reda za obe ponude
    assert _row(save.rows(1), 2)["total_rsd"] == Decimal(610) * 120  # type: ignore[attr-defined]
    other = _row(save.rows(2), 2)  # type: ignore[attr-defined]
    usd = Decimal(other["surcharge_other"]["USD"]["rate"])
    assert other["total_rsd"] == Decimal(600) * 120 + 10 * usd


@_AS_OWNER
def test_nov_kurs_cene_ponovo_bira_i_sobe(save: Save) -> None:
    """Kurs doplate je isti, ali ona posle promene vredi više evra."""
    from travelapi.pricing.price_index import apply_latest_rates

    _add_rate("2026-12-18", "USD", "10")
    tax = _surcharge("10", unit=_ROOM_NIGHTLY, currency="USD")
    assert _row(save(tax, prices=_TWO_OR_ONE), 4)["rooms_used"] == 2
    _add_rate("2026-12-19", "EUR", "20")
    assert apply_latest_rates() == {"EUR": 8}
    after = _row(save.rows(), 4)  # type: ignore[attr-defined]
    assert (after["rooms_used"], after["total_rsd"]) == (1, Decimal(420 * 20 + 1000))


@_AS_OWNER
def test_valuta_bez_kursa_nosi_oznaku_dok_kurs_ne_stigne(save: Save) -> None:
    from travelapi.pricing.price_index import apply_latest_rates

    two = _row(save(_surcharge("12", unit=_NIGHTLY, currency="TND")), 2)
    assert two["surcharge_other"] == {"TND": {"amount": "240.00", "rate": None}}
    assert (two["surcharges_unknown"], two["total_rsd"]) == (True, 600 * _EUR)
    assert apply_latest_rates() == {}

    _add_rate("2026-12-19", "TND", "35")
    assert apply_latest_rates() == {"TND": 4}
    two = _row(save.rows(), 2)  # type: ignore[attr-defined]
    assert (two["surcharges_unknown"], two["total_rsd"]) == (False, 600 * _EUR + 240 * 35)


def test_promena_samo_doplate_menja_indeks(save: Save) -> None:
    assert _row(save(_surcharge("5")), 2)["surcharge_amount"] == Decimal(10)
    assert _row(save(_surcharge("6")), 2)["surcharge_amount"] == Decimal(12)
    assert _row(save(), 2)["surcharge_amount"] == 0
