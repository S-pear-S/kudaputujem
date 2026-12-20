"""`GET /api/sitemap`: šta ulazi u mapu našeg sajta.

Samo ponude koje danas mogu da se kupe, i mesta koja ih imaju. Mesto obuhvata i mesta ispod sebe,
kao u pretrazi.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Response

from .. import db
from ..config import settings
from ..response_cache import cache
from ..search.models import ApiOut
from ..search.router import today_in_belgrade
from ..search.service import VISIBLE

router = APIRouter(prefix="/api", tags=["offer"])

#: Jedna mapa sme da ima 50.000 adresa; ostatak ostaje za mesta i početnu.
MAX_OFFERS = 45_000

_OFFERS = f"""
    SELECT o.id AS offer_id, o.slug, o.updated_at
    FROM offer o
    JOIN source s ON s.id = o.source_id
    JOIN agency a ON a.id = o.agency_id
    WHERE o.product_kind <> 'TRANSPORT' AND EXISTS (
        SELECT 1 FROM departure d
        WHERE d.offer_id = o.id AND d.start_date >= %(today)s AND {VISIBLE}
    )
"""


class SitemapOffer(ApiOut):
    offer_id: int
    slug: str
    updated_at: datetime


class SitemapResponse(ApiOut):
    #: Slug svakog mesta sa bar jednom ponudom.
    destinations: list[str]
    offers: list[SitemapOffer]


@router.get("/sitemap", response_model=SitemapResponse)
def sitemap(today: Annotated[date, Depends(today_in_belgrade)]) -> Response:
    return cache.get_or_make(("sitemap", today), lambda: _read(today))


def _read(today: date) -> SitemapResponse:
    args = {"today": today, "max_staleness_hours": settings.search_max_staleness_hours}
    with db.public_transaction() as conn:
        return SitemapResponse(destinations=_destinations(conn, args), offers=_offers(conn, args))


def _offers(conn: psycopg.Connection[db.Row], args: dict[str, object]) -> list[SitemapOffer]:
    rows = conn.execute(
        f"{_OFFERS} ORDER BY o.updated_at DESC, o.id LIMIT %(limit)s",
        {**args, "limit": MAX_OFFERS},
    )
    return [SitemapOffer(**row) for row in rows]


def _destinations(conn: psycopg.Connection[db.Row], args: dict[str, object]) -> list[str]:
    rows = conn.execute(
        f"""
        WITH RECURSIVE listed AS (
            SELECT id, parent_id, slug FROM destination
            WHERE id IN (SELECT destination_id FROM offer WHERE id IN (
                SELECT offer_id FROM ({_OFFERS}) active
            ))
            UNION
            SELECT d.id, d.parent_id, d.slug FROM destination d JOIN listed l ON d.id = l.parent_id
        )
        SELECT slug FROM listed ORDER BY slug
        """,  # nosec B608  # umeću se samo konstante
        args,
    )
    return [row["slug"] for row in rows]
