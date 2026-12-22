"""Kurs prema dinaru, za poređenje cena u različitim valutama i za valutu prikaza.

Preračunat iznos se prikazuje u valuti koju posetilac izabere (`pricing/display.py`), a uz njega i
iznos agencije u njenoj valuti.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import psycopg
from travelcore.enums import FxSource

from .. import db
from ..config import settings

log = logging.getLogger(__name__)

#: Koliko decimala čuva `fx_rate`. Kurs se zaokružuje pre računanja, da se iz reda u indeksu
#: uvek dobije isti iznos u dinarima.
_RATE_SCALE = Decimal("0.000001")


@dataclass(frozen=True)
class Rate:
    """Koliko RSD vredi jedinica valute, i odakle je to."""

    rsd: Decimal
    #: Datum kursne liste. Nema ga rezervni kurs ni dinar.
    published: date | None
    source: FxSource


def latest_rate(conn: psycopg.Connection[db.Row], currency: str) -> Rate | None:
    """Poslednji kurs iz baze, inače rezervni iz podešavanja uz upozorenje.

    `None` za valutu koja nije ni u bazi ni u podešavanjima. Kurs 1:1 se ne pretpostavlja,
    jer bi takvu ponudu stavio na vrh sortiranja po ceni.
    """
    if currency == "RSD":
        return Rate(Decimal(1).quantize(_RATE_SCALE), None, FxSource.NONE)

    row = conn.execute(
        "SELECT rate_rsd, rate_date FROM exchange_rate WHERE currency = %(currency)s "
        "ORDER BY rate_date DESC LIMIT 1",
        {"currency": currency},
    ).fetchone()
    if row is not None:
        return Rate(row["rate_rsd"], row["rate_date"], FxSource.NBS)

    fallback = settings.fallback_rates_rsd.get(currency)
    if fallback is None:
        log.warning("Nema kursa za %s ni u bazi ni u podešavanjima", currency)
        return None
    log.warning("Nema kursa za %s u bazi, koristi se rezervni %s", currency, fallback)
    return Rate(fallback.quantize(_RATE_SCALE), None, FxSource.FALLBACK)
