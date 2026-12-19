"""Adresa agencije za termin i upis klika."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .. import db
from ..errors import NotFoundError

#: Broj klikova na ponudu u poslednjih 30 dana. Broj dana piše i na sajtu.
CLICKS = """
    (SELECT count(*) FROM offer_click k
     WHERE k.offer_id = {offer} AND k.created_at >= now() - interval '30 days') AS clicks
"""

_HTTP = re.compile(r"https?://[^\s/]", re.IGNORECASE)


@dataclass(frozen=True)
class Target:
    departure_id: int
    offer_id: int
    agency_id: int
    url: str


def find_target(departure_id: int) -> Target:
    """Odredište je uvek adresa iz baze. Istekao termin i dalje vodi na sajt agencije, a
    isključen izvor ili agencija ne (ADR 0006)."""
    with db.transaction() as conn:
        row = conn.execute(
            """
            SELECT o.id AS offer_id, o.agency_id, o.url
            FROM departure d
            JOIN offer o ON o.id = d.offer_id
            JOIN source s ON s.id = o.source_id AND s.is_enabled
            JOIN agency a ON a.id = o.agency_id AND a.is_active
            WHERE d.id = %(departure_id)s
            """,
            {"departure_id": departure_id},
        ).fetchone()
    if row is None or not _HTTP.match(row["url"]):
        raise NotFoundError("Ponuda", code="offer_not_found")
    return Target(departure_id=departure_id, **row)


def record(target: Target) -> None:
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO offer_click (offer_id, agency_id, departure_id)
            VALUES (%(offer_id)s, %(agency_id)s, %(departure_id)s)
            """,
            {
                "offer_id": target.offer_id,
                "agency_id": target.agency_id,
                "departure_id": target.departure_id,
            },
        )
