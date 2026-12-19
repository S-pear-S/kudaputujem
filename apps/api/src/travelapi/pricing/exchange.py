"""Kurs prema dinaru, SAMO za poređenje cena u različitim valutama.

Korisniku se uvek prikazuje iznos u valuti agencije. Preračunat iznos se ne prikazuje.
"""

from __future__ import annotations

import logging
from decimal import Decimal

import psycopg

from .. import db
from ..config import settings

log = logging.getLogger(__name__)


def rate_to_rsd(conn: psycopg.Connection[db.Row], currency: str) -> Decimal | None:
    """Poslednji kurs iz baze, inače rezervni iz podešavanja uz upozorenje.

    `None` za valutu koja nije ni u bazi ni u podešavanjima. Kotlin je tu uzimao kurs 1:1,
    što bi takvu ponudu stavilo na vrh sortiranja po ceni.
    """
    if currency == "RSD":
        return Decimal("1")

    row = conn.execute(
        "SELECT rate_rsd FROM exchange_rate WHERE currency = %(currency)s AND rate_rsd > 0 "
        "ORDER BY rate_date DESC LIMIT 1",
        {"currency": currency},
    ).fetchone()
    if row is not None:
        rate: Decimal = row["rate_rsd"]
        return rate

    fallback = settings.fallback_rates_rsd.get(currency)
    if fallback is None:
        log.warning("Nema kursa za %s ni u bazi ni u podešavanjima", currency)
    else:
        log.warning("Nema kursa za %s u bazi, koristi se rezervni %s", currency, fallback)
    return fallback
