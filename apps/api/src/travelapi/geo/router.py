"""`GET /api/destinations`."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from .. import db
from ..accommodation.suggest import AccommodationSuggestion, suggest_accommodations
from ..response_cache import cache
from ..search.models import ApiOut
from ..search.router import today_in_belgrade
from .suggest import DestinationSuggestion, SuggestParams, suggest

router = APIRouter(prefix="/api", tags=["geo"])


class DestinationsResponse(ApiOut):
    data: list[DestinationSuggestion]
    #: Odvojeno od mesta: izbor vodi na pretragu po `accommodationId`.
    accommodations: list[AccommodationSuggestion]


@router.get("/destinations", response_model=DestinationsResponse)
def destinations(
    params: Annotated[SuggestParams, Query()],
    today: Annotated[date, Depends(today_in_belgrade)],
) -> Response:
    return cache.get_or_make((params, today), lambda: _find(params.q, today))


def _find(q: str, today: date) -> DestinationsResponse:
    with db.public_transaction() as conn:
        return DestinationsResponse(
            data=suggest(conn, q, today), accommodations=suggest_accommodations(conn, q, today)
        )
