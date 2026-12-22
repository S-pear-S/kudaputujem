"""Predlozi mesta dok korisnik kuca (`GET /api/destinations`)."""

from __future__ import annotations

from datetime import date

import psycopg
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel
from travelcore.normalize.text import normalize

from .. import db
from ..config import settings
from ..search.service import VISIBLE

MAX_SUGGESTIONS = 10

#: Od ove sličnosti ime važi za pogrešno otkucano (merenja: `docs/design/funkcije-v1.md`,
#: odeljak 3). Ispod nje "Pariz na moru" bi ponudio Pariz i Petrovac.
MIN_SIMILARITY = 0.45


class SuggestParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    q: str = Field(min_length=1, max_length=100)


class _Out(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class ParentOut(_Out):
    name_sr: str
    slug: str


class DestinationSuggestion(_Out):
    name_sr: str
    slug: str
    #: COUNTRY, REGION, CITY, RESORT ili ISLAND.
    kind: str
    parent: ParentOut | None
    #: Nijedna reč imena ne počinje upisanim tekstom, ime mu je samo slično. Korisnik bira sam.
    similar: bool
    #: Ponude sa bar jednim budućim terminom u mestu i svim podređenim mestima, kao u pretrazi.
    #: Mesto bez ponuda se i dalje nudi, sa nulom. Cenu ne obećava (isto kao kod smeštaja).
    active_offers: int


#: Koliko dobro kolona `name` odgovara upisanom tekstu. Isto pravilo važi i za smeštaje.
MATCH_RANK = """
    CASE WHEN name = %(q)s THEN 0
         WHEN starts_with(name, %(q)s) THEN 1
         WHEN ' ' || name LIKE '%% ' || %(q)s || '%%' THEN 2
         ELSE 3 END
"""

_SUGGEST = f"""
    WITH name AS (
        SELECT id AS destination_id, norm_text(name_sr) AS name, FALSE AS is_alias
        FROM destination
        UNION ALL
        -- Ime potvrđeno samo za jednu agenciju nije opšte ime mesta.
        SELECT destination_id, normalized, TRUE FROM destination_alias
        WHERE status = 'CONFIRMED' AND source_id IS NULL AND destination_id IS NOT NULL
    ),
    match AS (
        SELECT destination_id, is_alias, similarity(name, %(q)s) AS score, {MATCH_RANK} AS rank
        FROM name
    ),
    best AS (
        SELECT DISTINCT ON (destination_id) *
        FROM match
        WHERE rank < 3 OR score >= %(min_similarity)s::real
        ORDER BY destination_id, rank, score DESC, is_alias
    )
    SELECT found.*, active.offers AS active_offers
    FROM (
        SELECT d.id, d.name_sr, d.slug, d.kind, p.name_sr AS parent_name, p.slug AS parent_slug,
               b.rank = 3 AS similar,
               row_number() OVER (
                   ORDER BY b.rank, CASE WHEN b.rank = 3 THEN b.score END DESC, b.is_alias,
                            d.popularity DESC, norm_text(d.name_sr), d.id
               ) AS position
        FROM best b
        JOIN destination d ON d.id = b.destination_id AND d.is_active
        LEFT JOIN destination p ON p.id = d.parent_id
        ORDER BY position
        LIMIT %(limit)s
    ) found
    -- Broji se samo za najviše deset predloga, posle izbora.
    CROSS JOIN LATERAL (
        WITH RECURSIVE subtree AS (
            SELECT found.id AS id
            UNION
            SELECT child.id FROM destination child JOIN subtree t ON child.parent_id = t.id
        )
        SELECT count(*) AS offers
        FROM offer o
        JOIN source s ON s.id = o.source_id
        JOIN agency a ON a.id = o.agency_id
        WHERE o.destination_id IN (SELECT id FROM subtree)
          AND o.is_active AND o.product_kind <> 'TRANSPORT'
          AND EXISTS (
              SELECT 1 FROM departure d
              WHERE d.offer_id = o.id AND d.start_date >= %(today)s AND {VISIBLE}
          )
    ) active
    ORDER BY found.position
"""


def suggest(conn: psycopg.Connection[db.Row], q: str, today: date) -> list[DestinationSuggestion]:
    """Destinacije po našem ili stranom imenu.

    Prvo tačno ime, pa početak imena, pa početak bilo koje reči, i tek onda slična imena.
    """
    # Posle normalizacije ostaju samo slova, cifre i razmak, pa `%` i `_` ne stižu do LIKE.
    normalized = normalize(q)
    if not normalized:
        return []
    rows = conn.execute(
        _SUGGEST,
        {
            "q": normalized,
            "today": today,
            "min_similarity": MIN_SIMILARITY,
            "max_staleness_hours": settings.search_max_staleness_hours,
            "limit": MAX_SUGGESTIONS,
        },
    ).fetchall()
    return [
        DestinationSuggestion(
            name_sr=row["name_sr"],
            slug=row["slug"],
            kind=row["kind"],
            parent=None
            if row["parent_slug"] is None
            else ParentOut(name_sr=row["parent_name"], slug=row["parent_slug"]),
            similar=row["similar"],
            active_offers=row["active_offers"],
        )
        for row in rows
    ]
