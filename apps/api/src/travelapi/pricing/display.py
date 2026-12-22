"""Valuta prikaza: cene u evrima ili dinarima, po izboru posetioca (ADR 0006, tačka 31).

Iznos u izabranoj valuti računa se iz iznosa agencije i kursa koji važi u indeksu, pa se poređenje,
sortiranje i prikaz slažu. Cena agencije u njenoj valuti ostaje uz preračunatu.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

import psycopg
from travelcore.enums import FxSource

from .. import db
from ..config import settings
from .price_index import current_rate

_CENTS = Decimal("0.01")


class DisplayCurrency(StrEnum):
    EUR = "EUR"
    RSD = "RSD"


@dataclass(frozen=True)
class Display:
    """Izabrana valuta i kurs evra po kom se preračunava."""

    currency: DisplayCurrency
    eur_rsd: Decimal
    eur_source: FxSource
    #: Datum kursne liste, a za rezervni kurs dan kad je upisan u podešavanja.
    eur_date: date

    def amount(self, amount: Decimal, currency: str, amount_rsd: Decimal | None) -> Decimal:
        """Iznos agencije u izabranoj valuti. U istoj valuti se ne preračunava ništa.

        `amount_rsd` je iznos iz indeksa, već preračunat kursom te valute.
        """
        if currency == self.currency:
            return amount
        if amount_rsd is None:
            raise ValueError(f"nema iznosa u dinarima za cenu u {currency}")
        if self.currency is DisplayCurrency.RSD:
            return amount_rsd
        return (amount_rsd / self.eur_rsd).quantize(_CENTS, rounding=ROUND_HALF_UP)

    def to_rsd(self, amount: Decimal) -> Decimal:
        """Granica filtera, zadata u izabranoj valuti, u dinarima, kao što je i indeks."""
        if self.currency is DisplayCurrency.RSD:
            return amount
        return (amount * self.eur_rsd).quantize(_CENTS, rounding=ROUND_HALF_UP)


def display_for(conn: psycopg.Connection[db.Row], currency: DisplayCurrency) -> Display:
    rate = current_rate(conn, "EUR")
    if rate is None:
        raise RuntimeError("nema kursa za EUR ni u bazi ni u podešavanjima")
    published = rate.published if rate.published is not None else settings.fallback_rates_date
    return Display(currency, rate.rsd, rate.source, published)
