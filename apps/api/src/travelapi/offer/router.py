"""`GET /api/offers/{id}` i `GET /api/compare`."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response

from ..response_cache import cache
from ..search.router import today_in_belgrade
from . import service
from .models import CompareParams, CompareResponse, OfferDetail, OfferParams

router = APIRouter(prefix="/api", tags=["offer"])


@router.get("/offers/{offer_id}", response_model=OfferDetail)
def offer(
    offer_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    params: Annotated[OfferParams, Query()],
    today: Annotated[date, Depends(today_in_belgrade)],
) -> Response:
    return cache.get_or_make(
        (offer_id, params, today),
        lambda: service.get_offer(
            offer_id, params.adults, today, params.departure_id, params.currency
        ),
    )


@router.get("/compare", response_model=CompareResponse)
def compare(
    params: Annotated[CompareParams, Query()],
    today: Annotated[date, Depends(today_in_belgrade)],
) -> Response:
    return cache.get_or_make(
        (params, today),
        lambda: service.compare(params.items(), params.adults, today, params.currency),
    )
