"""`GET /api/search` i predlozi uz prazan rezultat."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response

from ..config import settings
from ..errors import SearchTooBroadError
from ..response_cache import cache
from ..visitor import is_visit, visitor_key
from . import misses, service, suggestions
from .models import SearchParams, SearchResponse, SuggestionsResponse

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
    if is_visit(request.headers):
        client = visitor_key(request.client.host) if request.client else "?"
        misses.record(params, response, today, client)
    return response


@router.get("/search/suggestions", response_model=SuggestionsResponse)
def search_suggestions(
    params: Annotated[SearchParams, Query()],
    today: Annotated[date, Depends(today_in_belgrade)],
) -> Response:
    """Predlozi uz praznu prvu stranu (ADR 0006 tačka 35). Web ih traži samo tada, pa obična
    pretraga ne košta više. Ne upisuje se u `search_miss`: to je već uradila sama pretraga."""
    params = suggestions.normalized(params)
    return cache.get_or_make(
        ("suggestions", params, today),
        lambda: suggestions.suggest(params, today),
        keep=suggestions.is_complete,
    )
