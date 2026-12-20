"""`GET /go/{departure_id}`: broji klik i preusmerava na sajt agencije.

Ruta je u API-ju, a ne u Next.js-u, jer samo ovde konekcija nosi adresu posetioca, bez koje
nema zaštite od ponovljenog klika.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, date, datetime
from typing import Annotated

import psycopg
from fastapi import APIRouter, Path, Request
from fastapi.responses import RedirectResponse

from ..visitor import visitor_key
from . import service
from .seen import seen

log = logging.getLogger(__name__)

router = APIRouter(tags=["click"])

# CUBOT je marka telefona.
_ROBOT = re.compile(r"(?<!cu)bot|crawl|spider|slurp|preview", re.IGNORECASE)


def utc_today() -> date:
    return datetime.now(UTC).date()


def _is_visit(request: Request) -> bool:
    """Robot koji se predstavlja i učitavanje unapred nisu klik."""
    headers = request.headers
    agent = headers.get("user-agent", "")
    purpose = headers.get("sec-purpose", "") + headers.get("purpose", "")
    return bool(agent) and not _ROBOT.search(agent) and "prefetch" not in purpose


@router.get("/go/{departure_id}", include_in_schema=False)
def go(
    departure_id: Annotated[int, Path(ge=1, le=2**63 - 1)], request: Request
) -> RedirectResponse:
    target = service.find_target(departure_id)
    client = visitor_key(request.client.host) if request.client else "?"
    if _is_visit(request) and seen.is_first(client, target.offer_id, utc_today()):
        try:
            service.record(target)
        except psycopg.Error:
            # Posetilac ide dalje i kad brojanje ne radi.
            log.exception("Klik na ponudu %s nije upisan", target.offer_id)
    return RedirectResponse(
        target.url,
        status_code=302,
        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"},
    )
