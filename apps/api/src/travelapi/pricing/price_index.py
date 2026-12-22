"""Puni `departure_price_index`: cena svakog termina za 1 do 8 odraslih, iz solvera.

Pretraga čita ovaj indeks i po istom broju filtrira, sortira i prikazuje
(docs/design/search-v1.md, odeljak 3). Termin koji solver ne ume da popuni za dati broj
odraslih nema red: cena se ne izmišlja.

U indeksu važi jedan kurs po valuti (docs/design/search-v2.md, odeljak 6). Nov kurs važi tek kad
ga `apply_latest_rates` primeni na sve redove te valute; do tada i nov upis uzima onaj iz indeksa.

Upis ponude sam osvežava njen indeks. Ponude čiji se sadržaj nije promenio preskaču upis,
pa se za termine upisane pre ovog modula (i posle promene kursa ili solvera) pokreće:

    cd apps/api && python -m travelapi.pricing.price_index
"""

from __future__ import annotations

import logging
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby
from typing import Any

import psycopg
from psycopg.types.json import Jsonb
from travelcore.enums import FxSource, PriceSlot, PricingBasis

from .. import db
from ..response_cache import data_changed
from .exchange import Rate, latest_rate
from .occupancy import MAX_ADULTS, OccupancySolver, PriceOption, Solution

log = logging.getLogger(__name__)

_CENTS = Decimal("0.01")
_solver = OccupancySolver()

#: Kolone `price_option p` koje čita solver, ovim imenima (vidi `price_option`).
PRICE_OPTION_COLUMNS = """
    p.room_code, p.room_name, p.capacity_adults, p.capacity_extra, p.capacity_total,
    p.min_paying, p.slot, p.pricing_basis, p.amount, p.currency, p.child_age_from, p.child_age_to
"""

#: Upisi ponuda drže deljenu bravu, a promena kursa isključivu. Bez nje bi upis koji je pročitao
#: stari kurs mogao da ga upiše pošto je nov već primenjen na sve ostale redove.
_RATES_LOCK = 1_701


def rebuild_offer(conn: psycopg.Connection[db.Row], offer_id: int) -> int:
    """Zamenjuje sve redove indeksa jedne ponude. Vraća broj upisanih redova.

    Radi u transakciji pozivaoca, pa ponuda i njen indeks nastaju ili padaju zajedno.
    """
    conn.execute("SELECT pg_advisory_xact_lock_shared(%(key)s)", {"key": _RATES_LOCK})
    conn.execute(
        "DELETE FROM departure_price_index WHERE offer_id = %(offer_id)s", {"offer_id": offer_id}
    )
    options = conn.execute(
        f"""
        SELECT d.id AS departure_id, d.nights, {PRICE_OPTION_COLUMNS}
        FROM departure d
        JOIN price_option p ON p.departure_id = d.id
        WHERE d.offer_id = %(offer_id)s
        ORDER BY d.id, p.id
        """,  # nosec B608  # umeće se samo konstanta
        {"offer_id": offer_id},
    ).fetchall()

    rates: dict[str, Rate | None] = {}
    rows: list[dict[str, Any]] = []
    for departure_id, group in groupby(options, key=lambda row: row["departure_id"]):
        departure_options = list(group)
        prices = [price_option(row) for row in departure_options]
        for adults in range(1, MAX_ADULTS + 1):
            solution = _solver.minimum_for_adults(prices, adults, departure_options[0]["nights"])
            if solution is None:
                continue
            if solution.currency not in rates:
                rates[solution.currency] = current_rate(conn, solution.currency)
            rate = rates[solution.currency]
            if rate is None:
                break
            rows.append(_index_row(departure_id, offer_id, adults, solution, rate))

    if rows:
        with conn.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO departure_price_index (
                    departure_id, offer_id, pax, rooms_used, total_amount, total_rsd,
                    per_person_rsd, currency, fx_rate, fx_date, fx_source, plan
                ) VALUES (
                    %(departure_id)s, %(offer_id)s, %(pax)s, %(rooms_used)s, %(total_amount)s,
                    %(total_rsd)s, %(per_person_rsd)s, %(currency)s, %(fx_rate)s,
                    %(fx_date)s, %(fx_source)s, %(plan)s
                )
                """,
                rows,
            )
    return len(rows)


def apply_latest_rates() -> dict[str, int]:
    """Primenjuje poslednji kurs na sve redove indeksa. Vraća broj izmenjenih redova po valuti.

    Solver se ne pokreće, jer je cena u valuti agencije ista. Sve ide u jednoj transakciji, pa
    pretraga ne vidi dva kursa iste valute.
    """
    changed: dict[str, int] = {}
    with db.transaction() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%(key)s)", {"key": _RATES_LOCK})
        currencies = conn.execute(
            "SELECT DISTINCT currency FROM departure_price_index ORDER BY currency"
        ).fetchall()
        for currency in (row["currency"] for row in currencies):
            rate = latest_rate(conn, currency)
            current = _indexed_rate(conn, currency)
            if rate is None or rate == current:
                continue
            if rate.source is FxSource.FALLBACK and current and current.source is FxSource.NBS:
                continue  # stara kursna lista je tačnija od rezervnog kursa
            changed[currency] = conn.execute(
                """
                UPDATE departure_price_index SET
                    total_rsd = round(total_amount * %(rate)s, 2),
                    per_person_rsd = round(round(total_amount * %(rate)s, 2) / pax, 2),
                    fx_rate = %(rate)s, fx_date = %(date)s, fx_source = %(source)s,
                    computed_at = now()
                WHERE currency = %(currency)s
                """,
                {
                    "rate": rate.rsd,
                    "date": rate.published,
                    "source": rate.source.value,
                    "currency": currency,
                },
            ).rowcount
            log.info("Kurs %s je sada %s, redova: %d", currency, rate.rsd, changed[currency])
        if changed:
            data_changed(conn)
    return changed


def current_rate(conn: psycopg.Connection[db.Row], currency: str) -> Rate | None:
    """Kurs koji već važi u indeksu, a za valutu koje tamo nema poslednji poznat."""
    return _indexed_rate(conn, currency) or latest_rate(conn, currency)


def _indexed_rate(conn: psycopg.Connection[db.Row], currency: str) -> Rate | None:
    row = conn.execute(
        "SELECT fx_rate, fx_date, fx_source FROM departure_price_index "
        "WHERE currency = %(currency)s LIMIT 1",
        {"currency": currency},
    ).fetchone()
    if row is None:
        return None
    return Rate(row["fx_rate"], row["fx_date"], FxSource(row["fx_source"]))


def rebuild_all() -> int:
    """Puni indeks za sve ponude, transakcija po ponudi. Vraća broj upisanih redova."""
    apply_latest_rates()
    with db.transaction() as conn:
        offer_ids = [row["id"] for row in conn.execute("SELECT id FROM offer ORDER BY id")]

    total = 0
    for offer_id in offer_ids:
        with db.transaction() as conn:
            total += rebuild_offer(conn, offer_id)
    with db.transaction() as conn:
        data_changed(conn)
    log.info("Indeks cena: %d ponuda, %d redova", len(offer_ids), total)
    return total


def price_option(row: db.Row) -> PriceOption:
    """Red pročitan kolonama iz `PRICE_OPTION_COLUMNS`."""
    return PriceOption(
        room_code=row["room_code"],
        room_name=row["room_name"],
        capacity_adults=row["capacity_adults"],
        capacity_extra=row["capacity_extra"],
        capacity_total=row["capacity_total"],
        min_paying=row["min_paying"],
        slot=PriceSlot(row["slot"]),
        pricing_basis=PricingBasis(row["pricing_basis"]),
        amount=row["amount"],
        currency=row["currency"],
        child_age_from=row["child_age_from"],
        child_age_to=row["child_age_to"],
    )


def _index_row(
    departure_id: int, offer_id: int, adults: int, solution: Solution, rate: Rate
) -> dict[str, Any]:
    total_rsd = (solution.total * rate.rsd).quantize(_CENTS, rounding=ROUND_HALF_UP)
    return {
        "departure_id": departure_id,
        "offer_id": offer_id,
        "pax": adults,
        "rooms_used": solution.room_count,
        "total_amount": solution.total,
        "total_rsd": total_rsd,
        "per_person_rsd": (total_rsd / adults).quantize(_CENTS, rounding=ROUND_HALF_UP),
        "currency": solution.currency,
        "fx_rate": rate.rsd,
        "fx_date": rate.published,
        "fx_source": rate.source.value,
        "plan": Jsonb(plan(solution)),
    }


def plan(solution: Solution) -> list[dict[str, Any]]:
    """Sobe rešenja, sa brojem soba istog tipa; isti oblik kao kolona `plan` u indeksu."""
    rooms = Counter((room.room_code, room.room_name) for room in solution.rooms)
    return [
        {"room_code": code, "room_name": name, "count": count}
        for (code, name), count in rooms.items()
    ]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        rebuild_all()
    finally:
        db.close_pool()
