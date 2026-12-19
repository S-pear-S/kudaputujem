"""Predlozi smeštaja po imenu, uz predloge mesta (`GET /api/destinations`)."""

from __future__ import annotations

from datetime import date

import psycopg
from travelcore.enums import AccommodationKind
from travelcore.normalize.text import canonical_accommodation_name

from .. import db
from ..config import settings
from ..geo.suggest import MATCH_RANK, MAX_SUGGESTIONS, MIN_SIMILARITY
from ..search.models import ApiOut
from ..search.service import VISIBLE


class AccommodationSuggestion(ApiOut):
    id: int
    name: str
    kind: AccommodationKind
    stars: float | None
    place: str
    country: str | None
    #: Ponude svih agencija sa bar jednim aktivnim terminom. Cenu ne obećava: broj odraslih se
    #: još ne zna, a pretraga posle kaže koliko ponuda nema cenu za njih.
    active_offers: int
    #: Ime je samo slično upisanom tekstu. Korisnik bira sam.
    similar: bool


# Ime koje čeka odluku (PENDING) je možda duplikat, pa se po njemu ne nudi. Smeštaj bez poznatog
# mesta nikad nema potvrđeno ime.
#
# Sličnost se meri prema najsličnijim rečima imena, a ne prema celom: agencija u ime upisuje i mesto
# ("Vila Zaharula, Lassi"). Sličnost celog imena samo odlučuje između jednakih.
#
# Red u `best` je isti kao na kraju, pa Postgres broji ponude samo dok ne nađe dovoljno smeštaja sa
# aktivnom ponudom, a ne za svaki koji počinje na upisano slovo.
_SUGGEST = f"""
    WITH match AS (
        SELECT accommodation_id, name, {MATCH_RANK} AS rank,
               strict_word_similarity(%(q)s, name) AS score
        FROM (
            SELECT accommodation_id, normalized AS name FROM accommodation_alias
            WHERE status = 'CONFIRMED' AND accommodation_id IS NOT NULL
        ) n
    ), best AS (
        SELECT accommodation_id, name, rank,
               CASE WHEN rank = 3 THEN -score END AS distance,
               CASE WHEN rank = 3 THEN -similarity(name, %(q)s) END AS whole_distance
        FROM (
            SELECT DISTINCT ON (accommodation_id) *
            FROM match
            WHERE rank < 3 OR score >= %(min_similarity)s::real
            ORDER BY accommodation_id, rank, score DESC, similarity(name, %(q)s) DESC
        ) one
        ORDER BY rank, distance, whole_distance, name, accommodation_id
    )
    SELECT acc.id, acc.name, acc.kind, acc.stars, p.name_sr AS place, c.name_sr AS country,
           active.offers AS active_offers, b.rank = 3 AS similar
    FROM best b
    JOIN accommodation acc ON acc.id = b.accommodation_id
    JOIN destination p ON p.id = acc.destination_id
    LEFT JOIN destination c ON c.kind = 'COUNTRY' AND c.country_code = p.country_code
    CROSS JOIN LATERAL (
        SELECT count(*) AS offers
        FROM offer o
        JOIN source s ON s.id = o.source_id
        JOIN agency a ON a.id = o.agency_id
        WHERE o.accommodation_id = acc.id AND o.is_active AND o.product_kind <> 'TRANSPORT'
          AND EXISTS (
              SELECT 1 FROM departure d
              WHERE d.offer_id = o.id AND d.start_date >= %(today)s AND {VISIBLE}
          )
    ) active
    WHERE active.offers > 0
    ORDER BY b.rank, b.distance, b.whole_distance, b.name, b.accommodation_id
    LIMIT %(limit)s
"""


def suggest_accommodations(
    conn: psycopg.Connection[db.Row], q: str, today: date
) -> list[AccommodationSuggestion]:
    """Isto pravilo i prag kao za mesta, nad skraćenim imenom: "hotel" i "vila" nisu deo imena."""
    canonical = canonical_accommodation_name(q)
    if not canonical:
        return []
    rows = conn.execute(
        _SUGGEST,
        {
            "q": canonical,
            "today": today,
            "min_similarity": MIN_SIMILARITY,
            "max_staleness_hours": settings.search_max_staleness_hours,
            "limit": MAX_SUGGESTIONS,
        },
    ).fetchall()
    return [AccommodationSuggestion(**row) for row in rows]
