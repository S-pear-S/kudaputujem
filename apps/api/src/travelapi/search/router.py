"""`GET /api/search`."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response

from ..config import settings
from ..errors import SearchTooBroadError
from ..response_cache import cache
from ..visitor import visitor_key
from . import misses, service
from .models import SearchParams, SearchResponse

router = APIRouter(prefix="/api", tags=["search"])


def today_in_belgrade() -> date:
    """Današnji dan u Srbiji. U lokalnom pregledu dan iz `PREVIEW_TODAY`."""
    return settings.preview_today or datetime.now(ZoneInfo("Europe/Belgrade")).date()


@router.get("/search", response_model=SearchResponse)
def search(
    request: Request,
    params: Annotated[SearchParams, Query()],
    today: Annotated[date, Depends(today_in_belgrade)],
) -> Response:
    response = cache.get_or_make(
        (params, today), lambda: service.search(params, today), remember=(SearchTooBroadError,)
    )
    client = visitor_key(request.client.host) if request.client else "?"
    misses.record(params, response, today, client)
    return response
