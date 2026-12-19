"""Klijent za komunikaciju sa /internal/* endpointima API-ja.

Skreper NE zna za bazu — sve ide kroz ovaj klijent.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from travelcore.models import IngestBatch, IngestResult, OfferIn, RunMetrics, RunSummary

from .settings import Settings
from .settings import settings as default_settings

log = logging.getLogger(__name__)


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
        )
        return self

    def __exit__(self, *args: object) -> None:
        if self._client:
            self._client.close()

    # -- javni API -------------------------------------------------------------

    def start_run(self, source_slug: str) -> int:
        """Otvara novu crawl runu. Vraca run_id."""
        # snake_case (ADR 0002: /internal/* je snake_case). Ranije je ovde stajalo
        # rucno pisano camelCase ("sourceSlug"/"runId") jer je poklapalo STARI Kotlin
        # API pre ADR 0002 ispravke; nikad azurirano kad je odluka promenjena, i nikad
        # provereno end-to-end dok nije napisan pravi ugovorni test (CLAUDE.md §7/§9).
        resp = self._post("/internal/runs", {"source_slug": source_slug})
        run_id: int = resp["run_id"]
        log.info("Runa #%d otvorena za %s", run_id, source_slug)
        return run_id

    def send_batch(
        self,
        run_id: int,
        offers: list[OfferIn],
        *,
        dry_run: bool = False,
    ) -> IngestResult:
        """Salje batch ponuda API-ju. Vraca rezultat ingesta."""
        batch = IngestBatch(
            run_id=run_id,
            source_slug=offers[0].source_slug if offers else "",
            offers=offers,
            dry_run=dry_run,
        )
        data = self._post(
            "/internal/ingest/offers",
            batch.model_dump(mode="json"),
        )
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
        data = self._post(
            f"/internal/runs/{run_id}/finish",
            summary.model_dump(mode="json"),
        )
        log.info(
            "Runa #%d zatvorena: status=%s, ponuda=%d",
            run_id,
            data["status"],
            summary.items_found,
        )
        return data

    # -- interni pomocnici -----------------------------------------------------

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        assert self._client is not None, "IngestClient mora biti koriscen kao context manager"
        resp = self._client.post(path, json=body)
        if not resp.is_success:
            raise RuntimeError(
                f"API greska {resp.status_code} na {path}: {resp.text[:200]}"
            )
        data: dict[str, Any] = resp.json()
        return data
