"""Odluka vlasnika o predlogu da su dva smeštaja isti (`docs/decisions/0007-normalizacija.md`).

Odluka odmah važi i za već upisane ponude. Red spojenog smeštaja ostaje u bazi, bez ponuda i
bez imena, a `merged_into_id` pamti sa čim je spojen.
"""

from __future__ import annotations

import psycopg
from travelcore.enums import AccommodationKind
from travelcore.models import AccommodationIn
from travelcore.normalize.text import canonical_accommodation_name

from .. import db
from ..errors import NotFoundError
from .resolver import fill_unknown, find_match, own_name_hit, propose


def confirm_same(conn: psycopg.Connection[db.Row], proposal_id: int) -> None:
    accommodation_id, candidate_id = _decide(conn, proposal_id, "CONFIRMED")
    _merge(conn, accommodation_id, candidate_id, by_owner=True)


def reject_same(conn: psycopg.Connection[db.Row], proposal_id: int) -> None:
    """Smeštaj ostaje poseban, a isti par se više ne predlaže."""
    accommodation_id, _ = _decide(conn, proposal_id, "REJECTED")
    _release_names(conn, accommodation_id)


def set_place(
    conn: psycopg.Connection[db.Row], accommodation_id: int, destination_id: int
) -> None:
    """Smeštaju sa nepoznatim mestom upisuje mesto i tek tada ga poredi sa ostalima u njemu."""
    row = _load(conn, accommodation_id)
    if row["destination_id"] is not None:
        return
    accommodation = _as_input(row)
    own_ids = [
        own_name_hit(conn, name["source_id"], accommodation, destination_id)
        for name in conn.execute(
            "SELECT DISTINCT source_id FROM accommodation_alias"
            " WHERE accommodation_id = %(id)s AND source_id IS NOT NULL ORDER BY source_id",
            {"id": accommodation_id},
        ).fetchall()
    ]
    match = find_match(
        conn, accommodation, canonical_accommodation_name(accommodation.name), destination_id
    )
    same_id = next((i for i in own_ids if i is not None), match.accommodation_id)

    params = {
        "id": accommodation_id,
        "destination_id": destination_id,
        "status": match.status.value,
    }
    conn.execute(
        "UPDATE accommodation SET destination_id = %(destination_id)s, updated_at = now()"
        " WHERE id = %(id)s",
        params,
    )
    conn.execute(
        "UPDATE accommodation_alias SET destination_id = %(destination_id)s, status = %(status)s"
        " WHERE accommodation_id = %(id)s AND destination_id IS NULL AND status <> 'REJECTED'",
        params,
    )
    if same_id is None:
        propose(conn, accommodation_id, match.proposals)
    else:
        _merge(conn, accommodation_id, same_id, by_owner=False)


def _decide(
    conn: psycopg.Connection[db.Row], proposal_id: int, status: str
) -> tuple[int, int]:
    row = conn.execute(
        """
        UPDATE accommodation_proposal SET status = %(status)s, decided_at = now()
        WHERE id = %(id)s AND status = 'PENDING'
        RETURNING accommodation_id, candidate_id
        """,
        {"id": proposal_id, "status": status},
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Predlog {proposal_id} koji čeka odluku", "proposal_not_found")
    return row["accommodation_id"], row["candidate_id"]


def _load(conn: psycopg.Connection[db.Row], accommodation_id: int) -> db.Row:
    row = conn.execute(
        "SELECT name, kind, stars, destination_id FROM accommodation WHERE id = %(id)s",
        {"id": accommodation_id},
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Smeštaj {accommodation_id}", "accommodation_not_found")
    return row


def _as_input(row: db.Row) -> AccommodationIn:
    return AccommodationIn(
        name=row["name"], kind=AccommodationKind(row["kind"]), stars=row["stars"]
    )


def _merge(
    conn: psycopg.Connection[db.Row], accommodation_id: int, into_id: int, *, by_owner: bool
) -> None:
    fill_unknown(conn, into_id, _as_input(_load(conn, accommodation_id)))
    params = {"from_id": accommodation_id, "into_id": into_id, "by_owner": by_owner}
    conn.execute(
        "UPDATE offer SET accommodation_id = %(into_id)s, updated_at = now()"
        " WHERE accommodation_id = %(from_id)s",
        params,
    )
    # Stari link na rezultate vodi na spojen smeštaj, i kad se spaja više puta zaredom.
    conn.execute(
        """
        UPDATE accommodation SET
            merged_into_id = %(into_id)s, updated_at = now()
        WHERE id = %(from_id)s OR merged_into_id = %(from_id)s
        """,
        params,
    )
    # Ime koje drugi smeštaj već ima od istog izvora ne sme da postoji dva puta.
    conn.execute(
        """
        DELETE FROM accommodation_alias kept USING accommodation_alias moved
        WHERE kept.accommodation_id = %(into_id)s AND moved.accommodation_id = %(from_id)s
          AND kept.normalized = moved.normalized
          AND kept.source_id IS NOT DISTINCT FROM moved.source_id
          AND kept.destination_id IS NOT DISTINCT FROM moved.destination_id
          AND norm_text(kept.raw_name) = norm_text(moved.raw_name)
        """,
        params,
    )
    conn.execute(
        """
        UPDATE accommodation_alias SET accommodation_id = %(into_id)s,
            decided_at = CASE WHEN %(by_owner)s THEN now() ELSE decided_at END
        WHERE accommodation_id = %(from_id)s
        """,
        params,
    )
    # Ostali predlozi za spojeni smeštaj sada se odnose na onaj sa kojim je spojen.
    conn.execute(
        """
        WITH waiting AS (
            DELETE FROM accommodation_proposal
            WHERE status = 'PENDING' AND %(from_id)s IN (accommodation_id, candidate_id)
            RETURNING accommodation_id, candidate_id, similarity
        ), moved AS (
            SELECT CASE WHEN accommodation_id = %(from_id)s THEN %(into_id)s::bigint
                        ELSE accommodation_id END AS accommodation_id,
                   CASE WHEN candidate_id = %(from_id)s THEN %(into_id)s::bigint
                        ELSE candidate_id END AS candidate_id,
                   similarity
            FROM waiting
        )
        INSERT INTO accommodation_proposal (accommodation_id, candidate_id, similarity)
        SELECT accommodation_id, candidate_id, similarity FROM moved
        WHERE accommodation_id <> candidate_id
        ON CONFLICT DO NOTHING
        """,
        params,
    )
    _release_names(conn, into_id)


def _release_names(conn: psycopg.Connection[db.Row], accommodation_id: int) -> None:
    """Kad smeštaj više ne čeka nijednu odluku, njegova imena ponovo važe za spajanje."""
    conn.execute(
        """
        UPDATE accommodation_alias SET status = 'CONFIRMED'
        WHERE accommodation_id = %(id)s AND status = 'PENDING' AND destination_id IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM accommodation_proposal
              WHERE accommodation_id = %(id)s AND status = 'PENDING'
          )
        """,
        {"id": accommodation_id},
    )
