"""Ugovor za `/internal/runs*`.

`OfferIn`/`IngestBatch`/`IngestResult`/`RunSummary` dolaze direktno iz `travelcore.models` —
to je OGLEDALO deljeno sa skreperom (§4.2). Ovi DTO-ovi nisu: `start_run`/`finish_run` oblik
je API-only, nije deo zajedničkog ugovora, pa žive ovde, ne u `travelcore`.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator
from travelcore.enums import SourceHealth
from travelcore.models import SiteBlock

#: Ključevi koje u `crawl_run.stats` piše sam API: ishod serija (`ingest/service.py`), zbir kruga
#: koji sledeći krug poredi (`crawl/check.py`) i adrese palih stranica (`crawl/service.py`).
#: `stats` iz zahteva ih ne sme prepisati (bezbednost-v2 B5); test_finish_stats proverava spisak.
API_STATS_KEYS = frozenset({"batches", "metrics", "failed_pages"})


class PausedSource(BaseModel):
    source_slug: str
    reason: str


class SourcesResponse(BaseModel):
    source_slugs: list[str]
    # Uključeni, ali se sada ne obilaze.
    paused: list[PausedSource]


class CacheResponse(BaseModel):
    """Stanje keša u procesu koji je odgovorio; svaki API proces zagreva svoj."""

    enabled: bool
    warm: bool


class SourceHealthOut(BaseModel):
    source_slug: str
    health: SourceHealth
    problems: list[str]


class HealthResponse(BaseModel):
    sources: list[SourceHealthOut]


class StartRunRequest(BaseModel):
    source_slug: str
    trigger_kind: str = "MANUAL"
    scraper_version: str | None = None


class StartRunResponse(BaseModel):
    run_id: int
    source_id: int
    source_slug: str
    crawl_delay_ms: int
    max_concurrency: int
    requires_browser: bool
    config: dict[str, Any]
    #: Posle ovoliko skreper prekida citanje. Produzava ga kad uredan krug traje duze.
    max_run_minutes: int
    #: Strana u poslednjem dobrom krugu; prazno dok ga nema.
    usual_pages: int | None


class CheckRunResponse(BaseModel):
    # Prazno znači da krug sme da se upiše.
    problems: list[str]


class FinishRunRequest(BaseModel):
    status: str = "OK"
    pages_fetched: int = 0
    # Adrese koje nisu odgovorile. Ponude sa tim `url`-om se u ovom krugu ne gase.
    failed_pages: list[str] = Field(default_factory=list)
    items_found: int = 0
    items_failed: int = 0
    error_message: str | None = None
    stats: dict[str, Any] = Field(default_factory=dict)
    # Preskače SUSPECT proveru. Koristi se kad je pad ponuda stvaran (kraj sezone).
    force: bool = False
    # Sajt nas je odbio; izvor se pauzira.
    site_block: SiteBlock | None = None

    @field_validator("stats")
    @classmethod
    def _no_api_keys(cls, value: dict[str, Any]) -> dict[str, Any]:
        if taken := sorted(API_STATS_KEYS & value.keys()):
            raise ValueError(f"stats ne sme da nosi ključ koji piše API: {', '.join(taken)}")
        return value


class FinishRunResponse(BaseModel):
    run_id: int
    status: str
    items_expired: int
    message: str
