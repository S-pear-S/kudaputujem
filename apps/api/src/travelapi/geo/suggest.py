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

#: Ponude sa bar jednim budućim terminom baš u mestu `t.id`, bez podređenih. Upit ga računa za
#: svako mesto posebno: spojen sa svim mestima odjednom, Postgres prolazi sve ponude redom.
_OFFERS_AT = f"""
    FROM offer o
    JOIN source s ON s.id = o.source_id
    JOIN agency a ON a.id = o.agency_id
    WHERE o.destination_id = t.id
      AND o.is_active AND o.product_kind <> 'TRANSPORT'
      AND EXISTS (
          SELECT 1 FROM departure d
          WHERE d.offer_id = o.id AND d.start_date >= %(today)s AND {VISIBLE}
      )
"""

# Među jednako dobrim pogocima prvo idu mesta sa ponudama, a mesto bez ponuda se i dalje vidi.
# Mesta se biraju drugačije nego što se ređaju: početak imena je bolji pogodak od početka druge
# reči, ali deset mesta bez ponuda zbog toga ne sme da istisne mesto sa ponudama. Tačno ime
# ostaje u svakom slučaju. Kod sličnih imena (rang 3) sličnost je važnija od ponuda, i u redosledu
# i u izboru: ko pogrešno otkuca ime traži najsličnije mesto, a ne slično koje ima ponude.
_SUGGEST = f"""
    WITH RECURSIVE name AS (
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
    ),
    -- Mesto `root` i sva podređena.
    subtree AS (
        SELECT destination_id AS root, destination_id AS id FROM best
        UNION
        SELECT t.root, child.id FROM destination child JOIN subtree t ON child.parent_id = t.id
    ),
    with_offers AS (
        SELECT DISTINCT t.root FROM subtree t
        WHERE (SELECT TRUE {_OFFERS_AT} LIMIT 1)
    ),
    ranked AS (
        SELECT place.*, b.rank, w.root IS NOT NULL AS any_offer,
               row_number() OVER (
                   ORDER BY b.rank, CASE WHEN b.rank = 3 THEN b.score END DESC,
                            w.root IS NULL, b.is_alias,
                            place.popularity DESC, norm_text(place.name_sr), place.id
               ) AS position
        FROM best b
        JOIN destination place ON place.id = b.destination_id AND place.is_active
        LEFT JOIN with_offers w ON w.root = place.id
    ),
    place AS (
        SELECT * FROM ranked
        ORDER BY rank = 0 DESC, any_offer AND rank < 3 DESC, position
        LIMIT %(limit)s
    )
    SELECT place.name_sr, place.slug, place.kind,
           p.name_sr AS parent_name, p.slug AS parent_slug, place.rank = 3 AS similar,
           -- Broji se samo za izabrana mesta.
           CASE WHEN place.any_offer THEN (
               SELECT sum((SELECT count(*) {_OFFERS_AT})) FROM subtree t WHERE t.root = place.id
           ) ELSE 0 END AS active_offers
    FROM place
    LEFT JOIN destination p ON p.id = place.parent_id
    ORDER BY place.position
"""


def suggest(conn: psycopg.Connection[db.Row], q: str, today: date) -> list[DestinationSuggestion]:
    """Destinacije po našem ili stranom imenu.

    Prvo tačno ime, pa početak imena, pa početak bilo koje reči, i tek onda slična imena. Unutar
    prve tri grupe prva su mesta sa ponudama, a slična imena idu po sličnosti.
    """
    # Posle normalizacije ostaju samo slova, cifre i razmak, pa `%` i `_` ne stižu do LIKE.
    normalized = normalize(q)
    if not normalized:
        return []
    # Postgres broj podređenih mesta precenjuje i zato upit prevodi (JIT) oko 100 ms, a sam posao
    # je oko 20 ms. Važi samo u ovoj transakciji.
    conn.execute("SET LOCAL jit = off")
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
