"""Adresa agencije za termin i upis klika."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from .. import db
from ..common.offer_link import leads_to_agency
from ..errors import NotFoundError

log = logging.getLogger(__name__)

#: Broj klikova na ponudu u poslednjih 30 dana. Broj dana piše i na sajtu.
CLICKS = """
    (SELECT count(*) FROM offer_click k
     WHERE k.offer_id = {offer} AND k.created_at >= now() - interval '30 days') AS clicks
"""

_TARGET = """
    SELECT o.id AS offer_id, o.agency_id, o.url, s.base_url, s.link_domains
    FROM departure d
    JOIN offer o ON o.id = d.offer_id
    JOIN source s ON s.id = o.source_id AND s.is_enabled
    JOIN agency a ON a.id = o.agency_id AND a.is_active
    WHERE d.id = %(departure_id)s
"""


@dataclass(frozen=True)
class Target:
    departure_id: int
    offer_id: int
    agency_id: int
    url: str


def find_target(departure_id: int) -> Target:
    """Odredište je uvek adresa iz baze. Istekao termin i dalje vodi na sajt agencije, a
    isključen izvor ili agencija ne (ADR 0006)."""
    with db.public_transaction() as conn:
        row = conn.execute(_TARGET, {"departure_id": departure_id}).fetchone()
    if row is None:
        raise NotFoundError("Ponuda", code="offer_not_found")
    # I ovde, ne samo pri upisu: ponuda može biti starija od provere ili od izmene domena.
    if not leads_to_agency(row["url"], row["base_url"], row["link_domains"]):
        log.warning("Link ponude %s ne vodi na sajt agencije: %s", row["offer_id"], row["url"])
        raise NotFoundError("Ponuda", code="offer_not_found")
    return Target(
        departure_id=departure_id,
        offer_id=row["offer_id"],
        agency_id=row["agency_id"],
        url=row["url"],
    )


def record(target: Target) -> None:
    with db.public_transaction() as conn:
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
