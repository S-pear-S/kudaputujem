"""`GET /api/destinations`."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response

from ..response_cache import cache
from .suggest import DestinationsResponse, SuggestParams, suggest

router = APIRouter(prefix="/api", tags=["geo"])


@router.get("/destinations", response_model=DestinationsResponse)
def destinations(params: Annotated[SuggestParams, Query()]) -> Response:
    return cache.get_or_make(params, lambda: DestinationsResponse(data=suggest(params.q)))
