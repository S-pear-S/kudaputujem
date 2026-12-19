"""Odluka vlasnika o imenu mesta koje nismo prepoznali.

Potvrda odmah ispravlja i ponude koje su već upisane: bez mesta one ne izlaze u pretrazi po
mestu, a nepromenjena ponuda preskače upis, pa se sama nikad ne bi popravila.
"""

from __future__ import annotations

import psycopg

from .. import db
from ..accommodation import review as accommodation_review
from ..errors import NotFoundError


def confirm_place(
    conn: psycopg.Connection[db.Row], alias_id: int, destination_id: int
) -> int:
    """Vraća broj ispravljenih ponuda."""
    destination = conn.execute(
        "SELECT country_code FROM destination WHERE id = %(id)s", {"id": destination_id}
    ).fetchone()
    if destination is None:
        raise NotFoundError(f"Mesto {destination_id}", "destination_not_found")
    alias = _decide(conn, alias_id, "CONFIRMED", destination_id)

    offers = conn.execute(
        """
        UPDATE offer SET destination_id = %(destination_id)s, country_code = %(country_code)s,
                         updated_at = now()
        WHERE destination_id IS NULL AND norm_text(destination_raw) = %(normalized)s
          AND (%(source_id)s::bigint IS NULL OR source_id = %(source_id)s)
        RETURNING accommodation_id
        """,
        {
            "destination_id": destination_id,
            "country_code": destination["country_code"],
            "normalized": alias["normalized"],
            "source_id": alias["source_id"],
        },
    ).fetchall()
    accommodation_ids = {row["accommodation_id"] for row in offers} - {None}
    for accommodation_id in sorted(accommodation_ids):
        accommodation_review.set_place(conn, accommodation_id, destination_id)
    return len(offers)


def reject_place(conn: psycopg.Connection[db.Row], alias_id: int) -> None:
    """Ime ostaje neprepoznato i više se ne nudi."""
    _decide(conn, alias_id, "REJECTED", None)


def _decide(
    conn: psycopg.Connection[db.Row], alias_id: int, status: str, destination_id: int | None
) -> db.Row:
    row = conn.execute(
        """
        UPDATE destination_alias SET status = %(status)s, destination_id = %(destination_id)s
        WHERE id = %(id)s AND status = 'PENDING'
        RETURNING normalized, source_id
        """,
        {"id": alias_id, "status": status, "destination_id": destination_id},
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Ime mesta {alias_id} koje čeka odluku", "alias_not_found")
    return row
