"""`GET /api/offers/{id}`."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response

from ..config import settings
from ..search.router import today_in_belgrade
from . import service
from .models import OfferDetail, OfferParams

router = APIRouter(prefix="/api", tags=["offer"])


@router.get("/offers/{offer_id}")
def offer(
    offer_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    params: Annotated[OfferParams, Query()],
    today: Annotated[date, Depends(today_in_belgrade)],
    response: Response,
) -> OfferDetail:
    result = service.get_offer(offer_id, params.adults, today, params.departure_id)
    response.headers["Cache-Control"] = f"public, max-age={settings.search_cache_seconds}"
    response.headers["Vary"] = "Origin"
    return result
