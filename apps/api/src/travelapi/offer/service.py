"""Detalji ponude i stanje svakog termina (docs/design/funkcije-v1.md, 1 i 1.1)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from .. import db
from ..config import settings
from ..errors import NotFoundError
from ..search.models import AgencyOut
from ..search.service import (
    WITHOUT_TRANSPORT,
    accommodation_out,
    departure_out,
    destination_out,
    price_out,
)
from .models import (
    DepartureState,
    OfferDepartureOut,
    OfferDetail,
    OfferState,
    RoomPriceOut,
    SurchargeOut,
)

# Isključen izvor ili agencija: ponuda nestaje odmah, bez roka za prikaz (ADR 0006).
_OFFER = """
    SELECT o.*, a.name AS agency_name, a.slug AS agency_slug,
           acc.name AS accommodation_name, acc.stars,
           dest.name_sr AS destination_name, dest.slug AS destination_slug,
           dest.country_code AS destination_country,
           o.last_seen_at >= now() - make_interval(hours => %(max_staleness_hours)s) AS is_fresh
    FROM offer o
    JOIN source s ON s.id = o.source_id AND s.is_enabled
    JOIN agency a ON a.id = o.agency_id AND a.is_active
    LEFT JOIN accommodation acc ON acc.id = o.accommodation_id
    LEFT JOIN destination dest ON dest.id = o.destination_id
    WHERE o.id = %(offer_id)s
"""

# Prošao termin je uvek istekao, a popunjen ima prednost nad nestalim. Rok za popunjen i nestao
# važi i kad termin u međuvremenu prođe, da se već sklonjen termin ne bi vratio na stranicu.
_DEPARTURES = f"""
    WITH term AS (
        SELECT d.*,
               CASE WHEN d.sold_out_at IS NOT NULL
                    THEN d.sold_out_at >= now() - make_interval(days => %(sold_out_days)s)
                    WHEN d.gone_at IS NOT NULL
                    THEN d.gone_at >= now() - make_interval(days => %(expired_days)s)
                    ELSE TRUE END AS in_time,
               CASE WHEN d.start_date < %(today)s THEN 'EXPIRED'
                    WHEN d.sold_out_at IS NOT NULL THEN 'SOLD_OUT'
                    WHEN d.gone_at IS NOT NULL THEN 'EXPIRED'
                    ELSE 'ACTIVE' END AS state
        FROM departure d WHERE d.offer_id = %(offer_id)s
    )
    SELECT d.id AS departure_id, d.start_date, d.end_date, d.nights, d.transport_type,
           COALESCE(d.board_type, o.board_type) AS board_type, d.departure_place_raw, d.state,
           NOT {WITHOUT_TRANSPORT} AS transport_included,
           i.total_amount, i.currency, i.plan,
           EXISTS (
               SELECT 1 FROM surcharge x
               WHERE x.offer_id = o.id AND x.kind = 'MANDATORY'
                 AND (x.departure_id IS NULL OR x.departure_id = d.id)
           ) AS has_mandatory_surcharges
    FROM term d
    JOIN offer o ON o.id = d.offer_id
    LEFT JOIN departure_price_index i ON i.departure_id = d.id AND i.pax = %(adults)s
    WHERE d.in_time AND d.start_date >= %(today)s - %(expired_days)s::int
      AND (d.state <> 'ACTIVE' OR %(is_current)s)
    ORDER BY d.state <> 'ACTIVE', d.start_date, d.end_date, d.id
"""


def get_offer(offer_id: int, adults: int, today: date) -> OfferDetail:
    """`today` zadaje pozivalac, kao u pretrazi."""
    with db.transaction() as conn:
        # Termini i cene moraju da budu iz istog stanja i kad ingest upisuje između upita.
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        offer = conn.execute(
            _OFFER,
            {
                "offer_id": offer_id,
                "max_staleness_hours": settings.search_max_staleness_hours,
            },
        ).fetchone()
        if offer is None:
            raise NotFoundError("Ponuda", code="offer_not_found")
        rows = conn.execute(
            _DEPARTURES,
            {
                "offer_id": offer_id,
                "adults": adults,
                "today": today,
                "expired_days": settings.expired_shown_days,
                "sold_out_days": settings.sold_out_shown_days,
                "is_current": offer["is_active"] and offer["is_fresh"],
            },
        ).fetchall()
        shown = [row["departure_id"] for row in rows]
        prices: defaultdict[int, list[RoomPriceOut]] = defaultdict(list)
        for row in conn.execute(
            "SELECT * FROM price_option WHERE departure_id = ANY(%(ids)s) ORDER BY id",
            {"ids": shown},
        ):
            prices[row["departure_id"]].append(_room_price(row))
        surcharges: defaultdict[int | None, list[SurchargeOut]] = defaultdict(list)
        for row in conn.execute(
            """
            SELECT * FROM surcharge
            WHERE offer_id = %(offer_id)s
              AND (departure_id IS NULL OR departure_id = ANY(%(ids)s))
            ORDER BY kind, id
            """,
            {"offer_id": offer_id, "ids": shown},
        ):
            surcharges[row["departure_id"]].append(_surcharge(row))

    departures = [
        OfferDepartureOut(
            **departure_out(row).model_dump(),
            state=row["state"],
            transport_included=row["transport_included"],
            estimate=None if row["total_amount"] is None else price_out(row, adults),
            prices=prices[row["departure_id"]],
            surcharges=surcharges[row["departure_id"]],
        )
        for row in rows
    ]
    state = _offer_state(offer, {departure.state for departure in departures})
    is_shown = state not in (OfferState.GONE, OfferState.STALE)
    return OfferDetail(
        offer_id=offer["id"],
        title=offer["title"],
        slug=offer["slug"],
        url=offer["url"],
        last_seen_at=offer["last_seen_at"],
        state=state,
        agency=AgencyOut(name=offer["agency_name"], slug=offer["agency_slug"]),
        accommodation=accommodation_out(offer),
        destination=destination_out({**offer, "country_code": offer["destination_country"]}),
        description=offer["description"],
        highlights=offer["highlights"],
        included=offer["included"],
        not_included=offer["not_included"],
        departures=departures,
        surcharges=surcharges[None] if is_shown else [],
    )


def _offer_state(offer: db.Row, states: set[DepartureState]) -> OfferState:
    if DepartureState.ACTIVE in states:
        return OfferState.ACTIVE
    if DepartureState.SOLD_OUT in states:
        return OfferState.SOLD_OUT
    if states:
        return OfferState.EXPIRED
    if offer["is_active"] and not offer["is_fresh"]:
        return OfferState.STALE
    return OfferState.GONE


def _room_price(row: db.Row) -> RoomPriceOut:
    return RoomPriceOut(**{name: row[name] for name in RoomPriceOut.model_fields})


def _surcharge(row: db.Row) -> SurchargeOut:
    return SurchargeOut(**{name: row[name] for name in SurchargeOut.model_fields})
