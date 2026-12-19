"""Puni `departure_price_index`: cena svakog termina za 1 do 8 odraslih, iz solvera.

Pretraga čita ovaj indeks i po istom broju filtrira, sortira i prikazuje
(docs/design/search-v1.md, odeljak 3). Termin koji solver ne ume da popuni za dati broj
odraslih nema red: cena se ne izmišlja.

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
from travelcore.enums import PriceSlot, PricingBasis

from .. import db
from .exchange import rate_to_rsd
from .occupancy import MAX_ADULTS, OccupancySolver, PriceOption, Solution

log = logging.getLogger(__name__)

_CENTS = Decimal("0.01")
_solver = OccupancySolver()


def rebuild_offer(conn: psycopg.Connection[db.Row], offer_id: int) -> int:
    """Zamenjuje sve redove indeksa jedne ponude. Vraća broj upisanih redova.

    Radi u transakciji pozivaoca, pa ponuda i njen indeks nastaju ili padaju zajedno.
    """
    conn.execute(
        "DELETE FROM departure_price_index WHERE offer_id = %(offer_id)s", {"offer_id": offer_id}
    )
    options = conn.execute(
        """
        SELECT d.id AS departure_id, d.nights, p.room_code, p.room_name, p.capacity_adults,
               p.capacity_extra, p.capacity_total, p.min_paying, p.slot, p.pricing_basis,
               p.amount, p.currency, p.child_age_from, p.child_age_to
        FROM departure d
        JOIN price_option p ON p.departure_id = d.id
        WHERE d.offer_id = %(offer_id)s
        ORDER BY d.id, p.id
        """,
        {"offer_id": offer_id},
    ).fetchall()

    rates: dict[str, Decimal | None] = {}
    rows: list[dict[str, Any]] = []
    for departure_id, group in groupby(options, key=lambda row: row["departure_id"]):
        departure_options = list(group)
        prices = [_price_option(row) for row in departure_options]
        for adults in range(1, MAX_ADULTS + 1):
            solution = _solver.minimum_for_adults(prices, adults, departure_options[0]["nights"])
            if solution is None:
                continue
            if solution.currency not in rates:
                rates[solution.currency] = rate_to_rsd(conn, solution.currency)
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
                    per_person_rsd, currency, plan
                ) VALUES (
                    %(departure_id)s, %(offer_id)s, %(pax)s, %(rooms_used)s, %(total_amount)s,
                    %(total_rsd)s, %(per_person_rsd)s, %(currency)s, %(plan)s
                )
                """,
                rows,
            )
    return len(rows)


def rebuild_all() -> int:
    """Puni indeks za sve ponude, transakcija po ponudi. Vraća broj upisanih redova."""
    with db.transaction() as conn:
        offer_ids = [row["id"] for row in conn.execute("SELECT id FROM offer ORDER BY id")]

    total = 0
    for offer_id in offer_ids:
        with db.transaction() as conn:
            total += rebuild_offer(conn, offer_id)
    log.info("Indeks cena: %d ponuda, %d redova", len(offer_ids), total)
    return total


def _price_option(row: db.Row) -> PriceOption:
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
    departure_id: int, offer_id: int, adults: int, solution: Solution, rate: Decimal
) -> dict[str, Any]:
    total_rsd = (solution.total * rate).quantize(_CENTS, rounding=ROUND_HALF_UP)
    rooms = Counter((room.room_code, room.room_name) for room in solution.rooms)
    return {
        "departure_id": departure_id,
        "offer_id": offer_id,
        "pax": adults,
        "rooms_used": solution.room_count,
        "total_amount": solution.total,
        "total_rsd": total_rsd,
        "per_person_rsd": (total_rsd / adults).quantize(_CENTS, rounding=ROUND_HALF_UP),
        "currency": solution.currency,
        "plan": Jsonb(
            [
                {"room_code": code, "room_name": name, "count": count}
                for (code, name), count in rooms.items()
            ]
        ),
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        rebuild_all()
    finally:
        db.close_pool()
