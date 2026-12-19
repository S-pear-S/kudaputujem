"""`GET /api/search`."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query

from . import service
from .models import SearchParams, SearchResponse

router = APIRouter(prefix="/api", tags=["search"])


def today_in_belgrade() -> date:
    return datetime.now(ZoneInfo("Europe/Belgrade")).date()


@router.get("/search")
def search(
    params: Annotated[SearchParams, Query()],
    today: Annotated[date, Depends(today_in_belgrade)],
) -> SearchResponse:
    return service.search(params, today)
