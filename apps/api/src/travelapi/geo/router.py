"""`GET /api/destinations`."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response

from ..config import settings
from .suggest import DestinationsResponse, SuggestParams, suggest

router = APIRouter(prefix="/api", tags=["geo"])


@router.get("/destinations")
def destinations(
    params: Annotated[SuggestParams, Query()], response: Response
) -> DestinationsResponse:
    data = suggest(params.q)
    response.headers["Cache-Control"] = f"public, max-age={settings.search_cache_seconds}"
    response.headers["Vary"] = "Origin"
    return DestinationsResponse(data=data)
