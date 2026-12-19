"""Predlozi destinacija dok korisnik kuca (`GET /api/destinations`)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel
from travelcore.normalize.text import normalize

from .. import db

MAX_SUGGESTIONS = 10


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


class DestinationsResponse(_Out):
    data: list[DestinationSuggestion]


def suggest(q: str) -> list[DestinationSuggestion]:
    """Destinacije kod kojih neka reč imena počinje sa `q`: prvo tačno ime, pa početak imena."""
    # Posle normalizacije ostaju samo slova, cifre i razmak, pa `%` i `_` ne stižu do LIKE.
    normalized = normalize(q)
    if not normalized:
        return []
    with db.transaction() as conn:
        rows = conn.execute(
            """
            SELECT d.name_sr, d.slug, d.kind, p.name_sr AS parent_name, p.slug AS parent_slug
            FROM (SELECT *, norm_text(name_sr) AS name FROM destination WHERE is_active) d
            LEFT JOIN destination p ON p.id = d.parent_id
            WHERE ' ' || d.name LIKE '%% ' || %(q)s || '%%'
            ORDER BY d.name = %(q)s DESC, starts_with(d.name, %(q)s) DESC,
                     d.popularity DESC, d.name, d.id
            LIMIT %(limit)s
            """,
            {"q": normalized, "limit": MAX_SUGGESTIONS},
        ).fetchall()
    return [
        DestinationSuggestion(
            name_sr=row["name_sr"],
            slug=row["slug"],
            kind=row["kind"],
            parent=None
            if row["parent_slug"] is None
            else ParentOut(name_sr=row["parent_name"], slug=row["parent_slug"]),
        )
        for row in rows
    ]
