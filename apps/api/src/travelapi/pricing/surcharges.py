"""Obavezne doplate iz baze, i cena sa njima.

`amounts` je jedini račun ukupne cene: koriste ga i indeks i solver u pretrazi i detaljima, pa ista
ponuda svuda ima isti iznos.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from functools import cached_property
from typing import Any

import psycopg
from travelcore.enums import Payable, SurchargeCode, SurchargeKind, SurchargeUnit
from travelcore.models import SurchargeIn
from travelcore.surcharges import Applied, Totals, applied

from .. import db

_CENTS = Decimal("0.01")


@dataclass(frozen=True)
class OfferSurcharges:
    """Doplate jedne ponude: zajedničke, i one koje važe samo za jedan termin."""

    shared: list[SurchargeIn] = field(default_factory=list)
    by_departure: dict[int, list[SurchargeIn]] = field(default_factory=lambda: defaultdict(list))

    def of(self, departure_id: int) -> Applied:
        own = self.by_departure.get(departure_id)
        return applied(self.shared, own) if own else self._shared_only

    @cached_property
    def _shared_only(self) -> Applied:
        return applied(self.shared, [])

    @property
    def currencies(self) -> set[str]:
        every: Iterable[SurchargeIn] = (
            *self.shared,
            *(s for group in self.by_departure.values() for s in group),
        )
        return {s.currency for s in every if s.currency is not None and s.amount}


@dataclass(frozen=True)
class Amounts:
    """Cena termina za jedan sastav. Imena su kao kolone u `departure_price_index`."""

    #: Cena agencije bez doplata, u njenoj valuti.
    total_amount: Decimal
    currency: str
    fx_rate: Decimal
    #: Cena sa poznatim obaveznim doplatama.
    total_rsd: Decimal
    surcharge_amount: Decimal
    surcharge_other: dict[str, dict[str, str | None]]
    surcharge_other_rsd: Decimal
    surcharges_unknown: bool


def amounts(base: Decimal, currency: str, fx_rate: Decimal, totals: Totals) -> Amounts:
    known = totals.by_currency()
    surcharge = known.pop(currency, Decimal(0))
    other: dict[str, dict[str, str | None]] = {
        code: {"amount": str(amount), "rate": str(totals.rates[code])}
        for code, amount in known.items()
    }
    other_rsd = sum((a * totals.rates[c] for c, a in known.items()), Decimal(0))
    without_rate: dict[str, Decimal] = {}
    for unknown in totals.unknown:
        if unknown.amount is not None and unknown.surcharge.currency is not None:
            code = unknown.surcharge.currency
            without_rate[code] = without_rate.get(code, Decimal(0)) + unknown.amount
    other |= {code: {"amount": str(a), "rate": None} for code, a in without_rate.items()}
    total_rsd = ((base + surcharge) * fx_rate + other_rsd).quantize(
        _CENTS, rounding=ROUND_HALF_UP
    )
    return Amounts(
        total_amount=base,
        currency=currency,
        fx_rate=fx_rate,
        total_rsd=total_rsd,
        surcharge_amount=surcharge,
        surcharge_other=other,
        surcharge_other_rsd=other_rsd,
        surcharges_unknown=bool(totals.unknown),
    )


def row_rates(row: Mapping[str, Any]) -> dict[str, Decimal]:
    """Kursevi po kojima je red izračunat; valuta bez kursa ostaje bez njega."""
    other = {
        code: Decimal(part["rate"])
        for code, part in row["surcharge_other"].items()
        if part["rate"] is not None
    }
    return {**other, row["currency"]: row["fx_rate"]}


def agency_total(row: Mapping[str, Any]) -> Decimal:
    """Ukupna cena sa doplatama u valuti agencije. Kad je sve u njoj, nema preračunavanja."""
    if not row["surcharge_other_rsd"]:
        total: Decimal = row["total_amount"] + row["surcharge_amount"]
        return total
    return Decimal(row["total_rsd"] / row["fx_rate"]).quantize(_CENTS, rounding=ROUND_HALF_UP)


def in_prices(conn: psycopg.Connection[db.Row]) -> bool:
    """Da li ijedna ponuda ima obaveznu doplatu. Dok je nema, sajt sme da kaže da su cene bez
    doplata; čim se pojavi, ta tvrdnja više nije tačna."""
    row = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM surcharge WHERE kind = 'MANDATORY') AS found"
    ).fetchone()
    return row is not None and bool(row["found"])


def read_mandatory(
    conn: psycopg.Connection[db.Row], offer_ids: Sequence[int]
) -> dict[int, OfferSurcharges]:
    """Sve obavezne doplate ovih ponuda. Ponuda bez njih ima prazan unos."""
    found = {offer_id: OfferSurcharges() for offer_id in offer_ids}
    rows = conn.execute(
        """
        SELECT offer_id, departure_id, code, name, kind, unit, amount, currency, payable, raw_text
        FROM surcharge WHERE offer_id = ANY(%(ids)s) AND kind = 'MANDATORY'
        ORDER BY id
        """,
        {"ids": list(offer_ids)},
    )
    for row in rows:
        surcharge = SurchargeIn(
            code=SurchargeCode(row["code"] or SurchargeCode.OTHER),
            name=row["name"],
            kind=SurchargeKind(row["kind"]),
            unit=SurchargeUnit(row["unit"]),
            amount=row["amount"],
            currency=row["currency"],
            payable=Payable(row["payable"]),
            raw_text=row["raw_text"],
        )
        offer = found[row["offer_id"]]
        if row["departure_id"] is None:
            offer.shared.append(surcharge)
        else:
            offer.by_departure[row["departure_id"]].append(surcharge)
    return found
