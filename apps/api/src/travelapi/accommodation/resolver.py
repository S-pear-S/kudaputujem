"""Spaja isti hotel koji dolazi sa više sajtova pod različitim imenom.

Nastao iz `accommodation/AccommodationResolver.kt`, uz svesna odstupanja: spaja se samo u
istom mestu (`docs/decisions/0003-accommodation-resolver-destinacija.md`) i samo kad se vrsta
objekta i zvezdice ne protive (`docs/design/normalizacija-v1.md`, 4.4).

"Hotel Porto Matina 3*", "PORTO MATINA HOTEL" i "porto matina" su isti objekat.
Kanonizacija (`travelcore.normalize.text.canonical_accommodation_name`) skida zvezdice i
reči hotel/vila/apartmani, pa se poredi ostatak.

Slično ime samo predlaže spajanje, a odlučuje vlasnik (`docs/decisions/0007-normalizacija.md`).
Pogrešno spojen hotel je najgori bug u ovom domenu: korisnik vidi cenu jednog, a rezerviše
drugi objekat.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

import psycopg
from psycopg.types.json import Jsonb
from travelcore.enums import AccommodationKind, AliasStatus
from travelcore.models import AccommodationIn
from travelcore.normalize.text import (
    canonical_accommodation_name,
    normalize,
    slugify,
    strip_stars,
)

from .. import db

log = logging.getLogger(__name__)

SIMILARITY_THRESHOLD = 0.90
"""Od ove sličnosti naviše se predlaže. Sličnost sama nikad ne spaja (ADR 0007)."""

MAX_PROPOSALS = 3


def resolve_or_create(
    conn: psycopg.Connection[db.Row],
    accommodation: AccommodationIn,
    destination_id: int | None,
    source_id: int,
    *,
    current_id: int | None = None,
) -> int | None:
    """`current_id` je smeštaj koji ista ponuda već ima. Bez njega bi smeštaj koji ne sme da
    se spoji po imenu dobijao nov red u svakom krugu."""
    canonical = canonical_accommodation_name(accommodation.name)
    if not canonical.strip():
        return None

    known_id = _external_id_hit(conn, source_id, accommodation)
    if known_id is not None:
        return known_id

    own_id = own_name_hit(conn, source_id, accommodation, destination_id)
    if own_id is not None:
        return own_id

    if current_id is not None and _still_fits(
        conn, current_id, accommodation, canonical, destination_id
    ):
        return current_id

    match = find_match(conn, accommodation, canonical, destination_id)
    if match.accommodation_id is not None:
        fill_unknown(conn, match.accommodation_id, accommodation)
        return match.accommodation_id

    created = _create(conn, accommodation, destination_id, canonical)
    _remember_alias(
        conn, created, source_id, destination_id, accommodation, canonical, match.status
    )
    propose(conn, created, match.proposals)
    return created


@dataclass(frozen=True)
class Match:
    """`accommodation_id` samo kad važe sva sigurna pravila (`normalizacija-v1.md`, 4.4)."""

    accommodation_id: int | None
    #: Smeštaj sa kojim je možda isti, i sličnost imena. O njima odlučuje vlasnik (ADR 0007).
    proposals: dict[int, Decimal]
    #: Za ime novog smeštaja. `PENDING` ime ne učestvuje u automatskom spajanju.
    status: AliasStatus


def find_match(
    conn: psycopg.Connection[db.Row],
    accommodation: AccommodationIn,
    canonical: str,
    destination_id: int | None,
) -> Match:
    if destination_id is None:
        # Dva nepoznata mesta nisu isto mesto, pa nema ni sa čim da se uporedi.
        return Match(None, {}, AliasStatus.PENDING)

    same_name = _same_name(conn, canonical, destination_id)
    candidates = [row["id"] for row in same_name if _compatible(accommodation, row)]
    if len(candidates) == 1 and _is_distinctive(canonical):
        return Match(candidates[0], {}, AliasStatus.CONFIRMED)

    similar = _similar_names(conn, canonical, destination_id)
    proposals = similar | {row["id"]: Decimal(1) for row in same_name}
    # Isto ime druge vrste ili zvezdica je po svemu što znamo drugi objekat: predlaže se, ali
    # njegovo ime ostaje u upotrebi.
    unsure = bool(candidates or similar)
    return Match(None, proposals, AliasStatus.PENDING if unsure else AliasStatus.CONFIRMED)


def _stars(name: str, stars: float | Decimal | None) -> float | None:
    """Zvezdice iz podatka, a kad ih nema, iz imena ("Hotel Marija 5*")."""
    return float(stars) if stars is not None else strip_stars(name)[1]


def _compatible(accommodation: AccommodationIn, existing: db.Row) -> bool:
    """Vrsta i zvezdice se ne protive. Podatak koji jedna strana nema ne smeta."""
    kinds = {accommodation.kind.value, existing["kind"]} - {AccommodationKind.OTHER.value}
    if len(kinds) > 1:
        return False
    stars = _stars(accommodation.name, accommodation.stars)
    existing_stars = _stars(existing["name"], existing["stars"])
    return stars is None or existing_stars is None or abs(stars - existing_stars) <= 0.5


def _external_id_hit(
    conn: psycopg.Connection[db.Row], source_id: int, accommodation: AccommodationIn
) -> int | None:
    """Isti izvor i ista oznaka na njegovom sajtu: ista stavka, bez obzira na mesto.

    Oznaka napravljena od imena (`slugify(ime)`, oba današnja adaptera) nije oznaka sa sajta:
    ne govori ništa više od imena, pa se preskače.
    """
    external_id = accommodation.external_id
    if external_id is None or external_id == slugify(accommodation.name):
        return None
    row = conn.execute(
        """
        SELECT accommodation_id FROM accommodation_alias
        WHERE accommodation_id IS NOT NULL AND status <> 'REJECTED'
          AND source_id = %(source_id)s AND external_id = %(external_id)s
        ORDER BY id
        LIMIT 1
        """,
        {"source_id": source_id, "external_id": external_id},
    ).fetchone()
    return row["accommodation_id"] if row else None


def own_name_hit(
    conn: psycopg.Connection[db.Row],
    source_id: int,
    accommodation: AccommodationIn,
    destination_id: int | None,
) -> int | None:
    """Isti izvor istim punim imenom u istom mestu zove isti objekat.

    Tako dve ponude za jedan smeštaj (bus i sopstveni prevoz) ostaju zajedno i kad je ime od
    jedne reči, i dok smeštaj čeka odluku. Ime koje je vlasnik potvrdio važi i kad se vrsta
    ili zvezdice protive.
    """
    if destination_id is None:
        return None
    rows = conn.execute(
        """
        SELECT a.id, a.name, a.kind, a.stars, n.decided_at
        FROM accommodation_alias n JOIN accommodation a ON a.id = n.accommodation_id
        WHERE n.source_id = %(source_id)s AND n.destination_id = %(destination_id)s
          AND norm_text(n.raw_name) = %(name)s AND n.status <> 'REJECTED'
        ORDER BY n.decided_at IS NULL, n.id
        """,
        {
            "source_id": source_id,
            "destination_id": destination_id,
            "name": normalize(accommodation.name),
        },
    ).fetchall()
    return next(
        (
            row["id"]
            for row in rows
            if row["decided_at"] is not None or _compatible(accommodation, row)
        ),
        None,
    )


def _still_fits(
    conn: psycopg.Connection[db.Row],
    current_id: int,
    accommodation: AccommodationIn,
    canonical: str,
    destination_id: int | None,
) -> bool:
    row = conn.execute(
        "SELECT name, kind, stars, destination_id FROM accommodation WHERE id = %(id)s",
        {"id": current_id},
    ).fetchone()
    if row is None:
        return False
    same_place = destination_id is None or row["destination_id"] == destination_id
    same_name = canonical_accommodation_name(row["name"]) == canonical
    return same_place and same_name and _compatible(accommodation, row)


def _same_name(
    conn: psycopg.Connection[db.Row], canonical: str, destination_id: int
) -> list[db.Row]:
    """Smeštaji sa istim skraćenim imenom u istom mestu (ADR 0003)."""
    return conn.execute(
        """
        SELECT id, name, kind, stars FROM accommodation
        WHERE id IN (
            SELECT accommodation_id FROM accommodation_alias
            WHERE status = 'CONFIRMED' AND normalized = %(canonical)s
              AND destination_id = %(destination_id)s
        )
        ORDER BY id
        """,
        {"canonical": canonical, "destination_id": destination_id},
    ).fetchall()


def fill_unknown(
    conn: psycopg.Connection[db.Row], accommodation_id: int, accommodation: AccommodationIn
) -> None:
    """Dopunjava vrstu i zvezdice koje smeštaj nema.

    Bez toga bi zapis "Marija", već spojen sa vilom, sutra primio i hotel istog imena.
    """
    conn.execute(
        """
        UPDATE accommodation SET
            kind = CASE WHEN kind = 'OTHER' THEN %(kind)s ELSE kind END,
            stars = COALESCE(stars, %(stars)s::numeric),
            updated_at = now()
        WHERE id = %(id)s
          AND ((kind = 'OTHER' AND %(kind)s <> 'OTHER')
               OR (stars IS NULL AND %(stars)s::numeric IS NOT NULL))
        """,
        {
            "id": accommodation_id,
            "kind": accommodation.kind.value,
            "stars": _stars(accommodation.name, accommodation.stars),
        },
    )


def _is_distinctive(canonical: str) -> bool:
    """Bar dve reči. "Marija" ili "Marija 2" može da bude više objekata u istom mestu."""
    return sum(not token.isdigit() for token in canonical.split()) >= 2


def _numbers(name: str) -> list[str]:
    return sorted(token for token in name.split() if token.isdigit())


def _similar_names(
    conn: psycopg.Connection[db.Row], canonical: str, destination_id: int
) -> dict[int, Decimal]:
    """Smeštaji sličnog, ali ne istog skraćenog imena u istom mestu, sa sličnošću.

    Drugi broj u imenu ("Sun Beach" i "Sun Beach 2") je drugi objekat, i ne predlaže se.
    """
    rows = conn.execute(
        """
        SELECT accommodation_id, normalized,
               similarity(normalized, %(canonical)s)::numeric(4, 3) AS score
        FROM accommodation_alias
        WHERE destination_id = %(destination_id)s AND accommodation_id IS NOT NULL
          AND status <> 'REJECTED' AND normalized <> %(canonical)s
          AND similarity(normalized, %(canonical)s) >= %(threshold)s
        ORDER BY score, accommodation_id DESC
        """,
        {
            "canonical": canonical,
            "destination_id": destination_id,
            "threshold": SIMILARITY_THRESHOLD,
        },
    ).fetchall()
    # Najbliži su poslednji, pa kod dva imena istog smeštaja ostaje veća sličnost.
    scores = {
        row["accommodation_id"]: row["score"]
        for row in rows
        if _numbers(row["normalized"]) == _numbers(canonical)
    }
    return dict(sorted(scores.items(), key=lambda item: -item[1])[:MAX_PROPOSALS])


def propose(
    conn: psycopg.Connection[db.Row], accommodation_id: int, proposals: dict[int, Decimal]
) -> None:
    for candidate_id, similarity in proposals.items():
        conn.execute(
            """
            INSERT INTO accommodation_proposal (accommodation_id, candidate_id, similarity)
            VALUES (%(accommodation_id)s, %(candidate_id)s, %(similarity)s)
            ON CONFLICT DO NOTHING
            """,
            {
                "accommodation_id": accommodation_id,
                "candidate_id": candidate_id,
                "similarity": similarity,
            },
        )


def _create(
    conn: psycopg.Connection[db.Row],
    accommodation: AccommodationIn,
    destination_id: int | None,
    canonical: str,
) -> int:
    slug = _unique_slug(conn, slugify(accommodation.name))
    row = conn.execute(
        """
        INSERT INTO accommodation
            (destination_id, slug, name, kind, stars, address, latitude, longitude,
             distance_to_beach_m, description, amenities, images)
        VALUES
            (%(destination_id)s, %(slug)s, %(name)s, %(kind)s, %(stars)s, %(address)s,
             %(latitude)s, %(longitude)s, %(distance_to_beach_m)s, %(description)s,
             %(amenities)s, %(images)s)
        RETURNING id
        """,
        {
            "destination_id": destination_id,
            "slug": slug,
            "name": accommodation.name.strip(),
            "kind": accommodation.kind.value,
            "stars": accommodation.stars,
            "address": accommodation.address,
            "latitude": accommodation.latitude,
            "longitude": accommodation.longitude,
            "distance_to_beach_m": accommodation.distance_to_beach_m,
            "description": accommodation.description,
            "amenities": Jsonb(accommodation.amenities),
            "images": Jsonb(accommodation.images),
        },
    ).fetchone()
    if row is None:  # pragma: no cover — RETURNING id posle uspešnog INSERT-a ne izostaje
        raise RuntimeError("INSERT ... RETURNING id nije vratio red")

    accommodation_id: int = row["id"]
    log.debug(
        "Nov smeštaj '%s' -> id %d (kanonski '%s')", accommodation.name, accommodation_id, canonical
    )
    return accommodation_id


def _unique_slug(conn: psycopg.Connection[db.Row], base: str) -> str:
    candidate = base or "smestaj"
    suffix = 2
    while (
        conn.execute(
            "SELECT 1 FROM accommodation WHERE slug = %(slug)s", {"slug": candidate}
        ).fetchone()
        is not None
    ):
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


def _remember_alias(
    conn: psycopg.Connection[db.Row],
    accommodation_id: int,
    source_id: int,
    destination_id: int | None,
    accommodation: AccommodationIn,
    canonical: str,
    status: AliasStatus,
) -> None:
    conn.execute(
        """
        INSERT INTO accommodation_alias
            (accommodation_id, source_id, destination_id, external_id, raw_name, normalized, status)
        VALUES
            (%(accommodation_id)s, %(source_id)s, %(destination_id)s, %(external_id)s,
             %(raw_name)s, %(normalized)s, %(status)s)
        ON CONFLICT (normalized, COALESCE(source_id, 0), COALESCE(destination_id, 0),
                     COALESCE(accommodation_id, 0), norm_text(raw_name)) DO NOTHING
        """,
        {
            "accommodation_id": accommodation_id,
            "source_id": source_id,
            "destination_id": destination_id,
            "external_id": accommodation.external_id,
            "raw_name": accommodation.name,
            "normalized": canonical,
            "status": status.value,
        },
    )
