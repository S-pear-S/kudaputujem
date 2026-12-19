"""`GET /api/search`."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Response

from ..config import settings
from . import service
from .models import SearchParams, SearchResponse

router = APIRouter(prefix="/api", tags=["search"])


def today_in_belgrade() -> date:
    """Današnji dan u Srbiji. U lokalnom pregledu dan iz `PREVIEW_TODAY`."""
    return settings.preview_today or datetime.now(ZoneInfo("Europe/Belgrade")).date()


@router.get("/search")
def search(
    params: Annotated[SearchParams, Query()],
    today: Annotated[date, Depends(today_in_belgrade)],
    response: Response,
) -> SearchResponse:
    result = service.search(params, today)
    # Samo uspešan odgovor; greška se ne kešira. Vary jer CORS zaglavlje zavisi od origina.
    response.headers["Cache-Control"] = f"public, max-age={settings.search_cache_seconds}"
    response.headers["Vary"] = "Origin"
    return result
