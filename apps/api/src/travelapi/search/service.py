"""Pretraga nad indeksom cena. Ista cena se sortira i prikazuje (docs/design/search-v1.md)."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import psycopg

from .. import db
from ..config import settings
from ..errors import NotFoundError
from .models import (
    AccommodationOut,
    AgencyOut,
    DepartureOut,
    DestinationOut,
    OfferCard,
    PriceOut,
    RoomOut,
    SearchParams,
    SearchResponse,
    SortBy,
)

_CENTS = Decimal("0.01")

# LEFT JOIN na indeks: termin bez cene za ovaj broj odraslih ne izlazi, ali se broji.
_FROM = """
    FROM departure d
    JOIN offer o ON o.id = d.offer_id
    JOIN source s ON s.id = o.source_id
    JOIN agency a ON a.id = o.agency_id
    LEFT JOIN departure_price_index i ON i.departure_id = d.id AND i.pax = %(adults)s
"""


def search(params: SearchParams, today: date) -> SearchResponse:
    """`today` zadaje pozivalac: prošli polasci ne izlaze, a test mora da bude ponovljiv."""
    with db.transaction() as conn:
        # Zbir i stranica moraju da vide isto stanje i kad ingest upisuje između dva upita.
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        where, args = _filters(conn, params, today)

        counts = conn.execute(
            f"""
            SELECT count(DISTINCT o.id) AS matching,
                   count(DISTINCT o.id) FILTER (WHERE i.departure_id IS NOT NULL) AS priced
            {_FROM} WHERE {where}
            """,
            args,
        ).fetchone()
        if counts is None:  # pragma: no cover — agregat bez GROUP BY uvek vraća jedan red
            raise RuntimeError("brojanje ponuda nije vratilo red")

        direction = params.sort_dir.sql
        # Ponudu predstavlja najjeftiniji termin, a kod sortiranja po datumu prvi po redu.
        shown_first = f"d.start_date {direction}, " if params.sort_by is SortBy.DATE else ""
        rows = conn.execute(
            f"""
            WITH chosen AS (
                SELECT DISTINCT ON (o.id)
                       o.id, o.title, o.url, o.last_seen_at, o.accommodation_id, o.destination_id,
                       a.name AS agency_name, a.slug AS agency_slug,
                       d.id AS departure_id, d.start_date, d.end_date, d.nights,
                       d.transport_type, COALESCE(d.board_type, o.board_type) AS board_type,
                       d.departure_place_raw,
                       i.total_rsd, i.total_amount, i.currency, i.plan,
                       count(*) OVER (PARTITION BY o.id) AS matching_departures
                {_FROM} WHERE {where} AND i.departure_id IS NOT NULL
                ORDER BY o.id, {shown_first}i.total_rsd, d.start_date, d.id
            ), page AS (
                SELECT * FROM chosen
                ORDER BY {params.sort_by.sql} {direction} NULLS LAST, id
                LIMIT %(limit)s OFFSET %(offset)s
            )
            SELECT page.*,
                   acc.name AS accommodation_name, acc.stars,
                   dest.name_sr AS destination_name, dest.slug AS destination_slug,
                   dest.country_code,
                   EXISTS (
                       SELECT 1 FROM surcharge x
                       WHERE x.offer_id = page.id AND x.kind = 'MANDATORY'
                         AND (x.departure_id IS NULL OR x.departure_id = page.departure_id)
                   ) AS has_mandatory_surcharges
            FROM page
            LEFT JOIN accommodation acc ON acc.id = page.accommodation_id
            LEFT JOIN destination dest ON dest.id = page.destination_id
            ORDER BY {params.sort_by.sql} {direction} NULLS LAST, page.id
            """,
            {
                **args,
                "limit": params.page_size,
                "offset": (params.page - 1) * params.page_size,
            },
        ).fetchall()

    total: int = counts["priced"]
    return SearchResponse(
        data=[_card(row, params.adults) for row in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
        total_pages=-(-total // params.page_size),
        has_next=params.page * params.page_size < total,
        unpriced_offers=counts["matching"] - total,
    )


def _filters(
    conn: psycopg.Connection[db.Row], params: SearchParams, today: date
) -> tuple[str, dict[str, Any]]:
    conditions = [
        "o.is_active",
        "s.is_enabled",
        "a.is_active",
        "d.is_available",
        "o.last_seen_at >= now() - make_interval(hours => %(max_staleness_hours)s)",
        "d.start_date >= %(date_from)s",
    ]
    args: dict[str, Any] = {
        "adults": params.adults,
        "max_staleness_hours": settings.search_max_staleness_hours,
        "date_from": max(today, params.date_from or today),
    }
    if params.date_to is not None:
        conditions.append("d.start_date <= %(date_to)s")
        args["date_to"] = params.date_to
    if params.transport_type is not None:
        conditions.append("d.transport_type = %(transport_type)s")
        args["transport_type"] = params.transport_type.value
    if params.board_type is not None:
        conditions.append("COALESCE(d.board_type, o.board_type) = %(board_type)s")
        args["board_type"] = params.board_type.value
    if params.destination_id is not None or params.destination_slug is not None:
        conditions.append("o.destination_id = ANY(%(destination_ids)s)")
        args["destination_ids"] = _destination_subtree(conn, params)
    return " AND ".join(conditions), args


def _destination_subtree(conn: psycopg.Connection[db.Row], params: SearchParams) -> list[int]:
    """Destinacija sa svim podređenim mestima."""
    root = "id = %(id)s" if params.destination_id is not None else "slug = %(slug)s"
    rows = conn.execute(
        f"""
        WITH RECURSIVE subtree AS (
            SELECT id FROM destination WHERE {root}
            UNION
            SELECT d.id FROM destination d JOIN subtree t ON d.parent_id = t.id
        )
        SELECT id FROM subtree
        """,
        {"id": params.destination_id, "slug": params.destination_slug},
    ).fetchall()
    if not rows:
        raise NotFoundError("Odredište", code="destination_not_found")
    return [row["id"] for row in rows]


def _card(row: db.Row, adults: int) -> OfferCard:
    accommodation = None
    if row["accommodation_name"] is not None:
        accommodation = AccommodationOut(name=row["accommodation_name"], stars=row["stars"])
    destination = None
    if row["destination_name"] is not None:
        destination = DestinationOut(
            id=row["destination_id"],
            name_sr=row["destination_name"],
            slug=row["destination_slug"],
            country_code=row["country_code"],
        )
    total: Decimal = row["total_amount"]
    return OfferCard(
        offer_id=row["id"],
        title=row["title"],
        url=row["url"],
        last_seen_at=row["last_seen_at"],
        agency=AgencyOut(name=row["agency_name"], slug=row["agency_slug"]),
        accommodation=accommodation,
        destination=destination,
        departure=DepartureOut(
            departure_id=row["departure_id"],
            start_date=row["start_date"],
            end_date=row["end_date"],
            nights=row["nights"],
            transport_type=row["transport_type"],
            board_type=row["board_type"],
            departure_place_raw=row["departure_place_raw"],
        ),
        matching_departures=row["matching_departures"],
        price=PriceOut(
            total_amount=total,
            per_person_amount=(total / adults).quantize(_CENTS, rounding=ROUND_HALF_UP),
            currency=row["currency"],
            adults=adults,
            rooms=[RoomOut(**room) for room in row["plan"]],
            has_mandatory_surcharges=row["has_mandatory_surcharges"],
        ),
    )
