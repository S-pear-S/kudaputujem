"""Endpointi koje koriste skreperi. Zaštićeni `X-Api-Key` zaglavljem (vidi `travelapi.app`).

Tok dnevnog kruga (`travelscrape daily`):
    GET  /internal/sources                 -> koji izvori i kojim redom
    ...runda za svaki izvor...
    GET  /internal/cache                   -> da li su najčešće pretrage spremne
    POST /internal/health                  -> uzbune, dnevni zbir i stanje svih izvora

Tok jedne runde:
    POST /internal/runs                    -> dobija run_id i podešavanja izvora
    POST /internal/runs/{id}/check         -> ceo krug naspram prethodnog, pre upisa
    POST /internal/ingest/offers           -> više puta, u batch-evima
    POST /internal/runs/{id}/finish        -> deaktivira što nije viđeno, proverava SUSPECT
"""

from __future__ import annotations

import hmac
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Header
from travelcore.models import RunMetrics

from .. import alerts, warmup
from ..config import settings
from ..errors import ForbiddenError
from . import check, health, pause, service
from .models import (
    CacheResponse,
    CheckRunResponse,
    FinishRunRequest,
    FinishRunResponse,
    HealthResponse,
    PausedSource,
    SourceHealthOut,
    SourcesResponse,
    StartRunRequest,
    StartRunResponse,
)

router = APIRouter(prefix="/internal", tags=["crawl"])


@router.get("/sources")
def enabled_sources() -> SourcesResponse:
    paused = pause.paused_sources()
    return SourcesResponse(
        source_slugs=[slug for slug in service.enabled_sources() if slug not in paused],
        paused=[PausedSource(source_slug=slug, reason=text) for slug, text in paused.items()],
    )


@router.get("/cache")
def cache_state() -> CacheResponse:
    return CacheResponse(enabled=warmup.is_enabled(), warm=warmup.is_warm())


@router.post("/health")
def notify_health() -> HealthResponse:
    alerts.notify_all()
    states = health.all_states(datetime.now(UTC))
    alerts.send_daily_summary(states)
    return HealthResponse(
        sources=[
            SourceHealthOut(
                source_slug=state.slug,
                health=state.health,
                problems=[problem.text for problem in state.problems],
            )
            for state in states
        ]
    )


@router.post("/runs")
def start_run(request: StartRunRequest) -> StartRunResponse:
    return service.start(request)


@router.post("/runs/{run_id}/check")
def check_run(run_id: int, metrics: RunMetrics) -> CheckRunResponse:
    return CheckRunResponse(problems=check.check(run_id, metrics))


@router.post("/runs/{run_id}/finish")
def finish_run(
    run_id: int,
    request: FinishRunRequest,
    x_admin_key: Annotated[str, Header()] = "",
) -> FinishRunResponse:
    # `force` preskace SUSPECT i moze da ugasi sve ponude izvora, pa kljuc skrepera sam nije
    # dovoljan: trazi se i ADMIN kljuc (bezbednost-v2 B2). Krug tada ostaje otvoren.
    if request.force and not hmac.compare_digest(
        x_admin_key.encode(), settings.admin_api_key.encode()
    ):
        raise ForbiddenError("force=true traži ADMIN ključ (X-Admin-Key)", "force_requires_admin")
    return service.finish(run_id, request)
