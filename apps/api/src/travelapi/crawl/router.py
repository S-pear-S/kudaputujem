"""Endpointi koje koriste skreperi. Zaštićeni `X-Api-Key` zaglavljem (vidi `travelapi.app`).

Tok dnevnog kruga (`travelscrape daily`):
    GET  /internal/sources                 -> koji izvori i kojim redom
    ...runda za svaki izvor...
    GET  /internal/cache                   -> da li su najčešće pretrage spremne
    POST /internal/health                  -> uzbune i stanje svih izvora

Tok jedne runde:
    POST /internal/runs                    -> dobija run_id i podešavanja izvora
    POST /internal/runs/{id}/check         -> ceo krug naspram prethodnog, pre upisa
    POST /internal/ingest/offers           -> više puta, u batch-evima
    POST /internal/runs/{id}/finish        -> deaktivira što nije viđeno, proverava SUSPECT
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter
from travelcore.models import RunMetrics

from .. import alerts, warmup
from . import check, health, service
from .models import (
    CacheResponse,
    CheckRunResponse,
    FinishRunRequest,
    FinishRunResponse,
    HealthResponse,
    SourceHealthOut,
    SourcesResponse,
    StartRunRequest,
    StartRunResponse,
)

router = APIRouter(prefix="/internal", tags=["crawl"])


@router.get("/sources")
def enabled_sources() -> SourcesResponse:
    return SourcesResponse(source_slugs=service.enabled_sources())


@router.get("/cache")
def cache_state() -> CacheResponse:
    return CacheResponse(enabled=warmup.is_enabled(), warm=warmup.is_warm())


@router.post("/health")
def notify_health() -> HealthResponse:
    alerts.notify_all()
    return HealthResponse(
        sources=[
            SourceHealthOut(
                source_slug=state.slug,
                health=state.health,
                problems=[problem.text for problem in state.problems],
            )
            for state in health.all_states(datetime.now(UTC))
        ]
    )


@router.post("/runs")
def start_run(request: StartRunRequest) -> StartRunResponse:
    return service.start(request)


@router.post("/runs/{run_id}/check")
def check_run(run_id: int, metrics: RunMetrics) -> CheckRunResponse:
    return CheckRunResponse(problems=check.check(run_id, metrics))


@router.post("/runs/{run_id}/finish")
def finish_run(run_id: int, request: FinishRunRequest) -> FinishRunResponse:
    return service.finish(run_id, request)
