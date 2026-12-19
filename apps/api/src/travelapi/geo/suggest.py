"""Predlozi destinacija dok korisnik kuca (`GET /api/destinations`)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel
from travelcore.normalize.text import normalize

from .. import db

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


class DestinationsResponse(_Out):
    data: list[DestinationSuggestion]


_SUGGEST = """
    WITH name AS (
        SELECT id AS destination_id, norm_text(name_sr) AS name, FALSE AS is_alias
        FROM destination
        UNION ALL
        -- Ime potvrđeno samo za jednu agenciju nije opšte ime mesta.
        SELECT destination_id, normalized, TRUE FROM destination_alias
        WHERE status = 'CONFIRMED' AND source_id IS NULL AND destination_id IS NOT NULL
    ),
    match AS (
        SELECT destination_id, is_alias, similarity(name, %(q)s) AS score,
               CASE WHEN name = %(q)s THEN 0
                    WHEN starts_with(name, %(q)s) THEN 1
                    WHEN ' ' || name LIKE '%% ' || %(q)s || '%%' THEN 2
                    ELSE 3 END AS rank
        FROM name
    ),
    best AS (
        SELECT DISTINCT ON (destination_id) *
        FROM match
        WHERE rank < 3 OR score >= %(min_similarity)s::real
        ORDER BY destination_id, rank, score DESC, is_alias
    )
    SELECT d.name_sr, d.slug, d.kind, p.name_sr AS parent_name, p.slug AS parent_slug,
           b.rank = 3 AS similar
    FROM best b
    JOIN destination d ON d.id = b.destination_id AND d.is_active
    LEFT JOIN destination p ON p.id = d.parent_id
    ORDER BY b.rank, CASE WHEN b.rank = 3 THEN b.score END DESC, b.is_alias,
             d.popularity DESC, norm_text(d.name_sr), d.id
    LIMIT %(limit)s
"""


def suggest(q: str) -> list[DestinationSuggestion]:
    """Destinacije po našem ili stranom imenu.

    Prvo tačno ime, pa početak imena, pa početak bilo koje reči, i tek onda slična imena.
    """
    # Posle normalizacije ostaju samo slova, cifre i razmak, pa `%` i `_` ne stižu do LIKE.
    normalized = normalize(q)
    if not normalized:
        return []
    with db.public_transaction() as conn:
        rows = conn.execute(
            _SUGGEST,
            {"q": normalized, "min_similarity": MIN_SIMILARITY, "limit": MAX_SUGGESTIONS},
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
        )
        for row in rows
    ]
