"""Endpointi koje koriste skreperi. Zaštićeni `X-Api-Key` zaglavljem (vidi `travelapi.app`).

Tok jedne runde:
    POST /internal/runs                    -> dobija run_id i podešavanja izvora
    POST /internal/runs/{id}/check         -> ceo krug naspram prethodnog, pre upisa
    POST /internal/ingest/offers           -> više puta, u batch-evima
    POST /internal/runs/{id}/finish        -> deaktivira što nije viđeno, proverava SUSPECT
"""

from __future__ import annotations

from fastapi import APIRouter
from travelcore.models import RunMetrics

from . import check, service
from .models import (
    CheckRunResponse,
    FinishRunRequest,
    FinishRunResponse,
    StartRunRequest,
    StartRunResponse,
)

router = APIRouter(prefix="/internal", tags=["crawl"])


@router.post("/runs")
def start_run(request: StartRunRequest) -> StartRunResponse:
    return service.start(request)


@router.post("/runs/{run_id}/check")
def check_run(run_id: int, metrics: RunMetrics) -> CheckRunResponse:
    return CheckRunResponse(problems=check.check(run_id, metrics))


@router.post("/runs/{run_id}/finish")
def finish_run(run_id: int, request: FinishRunRequest) -> FinishRunResponse:
    return service.finish(run_id, request)
