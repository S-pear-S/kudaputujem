"""Klijent za komunikaciju sa /internal/* endpointima API-ja.

Skreper NE zna za bazu — sve ide kroz ovaj klijent.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import httpx
from tenacity import (
    Retrying,
    before_sleep_log,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)
from travelcore.models import IngestBatch, IngestResult, OfferIn, RunMetrics, RunSummary

from .settings import Settings
from .settings import settings as default_settings

log = logging.getLogger(__name__)


class ApiUnavailableError(RuntimeError):
    """API nije odgovorio ili je vratio 5xx; isti zahtev kasnije može da uspe."""


@dataclass(frozen=True)
class StartedRun:
    run_id: int
    #: Najduze citanje sajta, iz `source.max_run_minutes`.
    max_minutes: float = 180
    #: Strana u poslednjem dobrom krugu; 0 dok ga nema.
    usual_pages: int = 0

    def time_limit_s(self, delay_s: float) -> float:
        """Rok za citanje. Uredan krug traje najmanje strane puta razmak, pa rok nikad nije kraci od
        dva takva kruga: inace bi velik izvor padao svakog dana."""
        return max(self.max_minutes * 60, 2 * self.usual_pages * delay_s)


class IngestClient:
    """Tanki HTTP klijent oko /internal API endpointa."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._cfg = settings or default_settings
        self._client: httpx.Client | None = None

    def __enter__(self) -> IngestClient:
        self._client = httpx.Client(
            base_url=self._cfg.api_url,
            headers={
                "X-API-Key": self._cfg.ingest_api_key,
                "Content-Type": "application/json",
            },
            timeout=60.0,
            # Preusmeravanje se ne prati: httpx bi `X-API-Key` i `X-Admin-Key` poslao i na http
            # i na drugi host (skida samo `Authorization`). 3xx je greška (bezbednost-v2 C4).
            follow_redirects=False,
        )
        return self

    def __exit__(self, *args: object) -> None:
        if self._client:
            self._client.close()

    # -- javni API -------------------------------------------------------------

    def enabled_sources(self) -> tuple[list[str], dict[str, str]]:
        """Izvori redom kojim treba da se obidju, i pauzirani sa razlogom."""
        data = self._retrying("GET", "/internal/sources")
        paused = {source["source_slug"]: source["reason"] for source in data["paused"]}
        return data["source_slugs"], paused

    def cache_is_warm(self) -> bool | None:
        """Da li su najcesce pretrage izracunate nad novim podacima; `None`: API ih ne greje."""
        data = self._retrying("GET", "/internal/cache")
        return bool(data["warm"]) if data["enabled"] else None

    def notify_health(self) -> list[dict[str, Any]]:
        """API salje uzbune za izvore cije je stanje novo, i vraca stanje svih."""
        states: list[dict[str, Any]] = self._retrying("POST", "/internal/health")["sources"]
        return states

    def start_run(self, source_slug: str, trigger: str = "MANUAL") -> StartedRun:
        """Otvara novu crawl runu."""
        # snake_case (ADR 0002: /internal/* je snake_case); oblik cuva ugovorni test.
        resp = self._post("/internal/runs", {"source_slug": source_slug, "trigger_kind": trigger})
        run = StartedRun(
            run_id=resp["run_id"],
            max_minutes=resp.get("max_run_minutes", StartedRun.max_minutes),
            usual_pages=resp.get("usual_pages") or 0,
        )
        log.info("Runa #%d otvorena za %s", run.run_id, source_slug)
        return run

    def send_batch(
        self,
        run_id: int,
        offers: list[OfferIn],
        *,
        dry_run: bool = False,
        batch_key: str | None = None,
    ) -> IngestResult:
        """Salje batch ponuda API-ju. Vraca rezultat ingesta.

        Sa `batch_key` se batch bez odgovora salje ponovo: API ga po kljucu broji jednom.
        """
        batch = IngestBatch(
            run_id=run_id,
            source_slug=offers[0].source_slug if offers else "",
            offers=offers,
            dry_run=dry_run,
            batch_key=batch_key,
        )
        body = batch.model_dump(mode="json")
        if batch_key is None:
            data = self._post("/internal/ingest/offers", body)
        else:
            data = self._retrying("POST", "/internal/ingest/offers", body)
        result = IngestResult(**data)
        log.debug(
            "Batch %d ponuda: +%d ~%d =%d !%d",
            len(offers),
            result.created,
            result.updated,
            result.unchanged,
            result.failed,
        )
        return result

    def check_run(self, run_id: int, metrics: RunMetrics) -> list[str]:
        """Razlozi zbog kojih ceo krug ne treba upisati; prazno znaci da je u redu."""
        data = self._post(f"/internal/runs/{run_id}/check", metrics.model_dump(mode="json"))
        problems: list[str] = data["problems"]
        return problems

    def finish_run(self, run_id: int, summary: RunSummary) -> dict[str, Any]:
        """Zatvara runu. Vraca odgovor API-ja, jer on odlucuje o konacnom statusu."""
        # ADMIN kljuc ide samo uz `force`, jedini deo koji ga trazi (bezbednost-v2 B2).
        admin = self._cfg.admin_api_key
        headers = {"X-Admin-Key": admin} if summary.force and admin else None
        data = self._request(
            "POST",
            f"/internal/runs/{run_id}/finish",
            summary.model_dump(mode="json"),
            headers=headers,
        )
        log.info(
            "Runa #%d zatvorena: status=%s, ponuda=%d",
            run_id,
            data["status"],
            summary.items_found,
        )
        return data

    # -- interni pomocnici -----------------------------------------------------

    def _retrying(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        attempts = Retrying(
            retry=retry_if_exception_type(ApiUnavailableError),
            stop=stop_after_attempt(4),
            wait=wait_exponential(multiplier=self._cfg.api_retry_wait_s, max=60),
            before_sleep=before_sleep_log(log, logging.WARNING),
            reraise=True,
        )
        return attempts(self._request, method, path, body)

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", path, body)

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        assert self._client is not None, "IngestClient mora biti koriscen kao context manager"
        try:
            resp = self._client.request(method, path, json=body, headers=headers)
        except httpx.TransportError as exc:
            raise ApiUnavailableError(f"API nije odgovorio na {path}: {exc!r}") from exc
        if not resp.is_success:
            error = ApiUnavailableError if resp.is_server_error else RuntimeError
            raise error(f"API greska {resp.status_code} na {path}: {resp.text[:200]}")
        data: dict[str, Any] = resp.json()
        return data
