"""Orkestrira scraping runu od pocetka do kraja.

Tok:
    1. Uzme adapter iz registra
    2. Proveri robots.txt za sve dozvoljene domene
    3. Otvori runu na API-ju; runu koju je pad ostavio otvorenom API tada zatvara
    4. Skrepuje ponude kroz adapter, najduze koliko izvor sme da traje
    5. API uporedi ceo krug sa prethodnim; pokvaren krug se ne upisuje
    6. Salje ponude u batchevima
    7. Zatvori runu sa summary-jem
"""

from __future__ import annotations

import asyncio
import logging
import time
from itertools import batched

from travelcore.models import CellCounts, OfferIn, RunMetrics, RunSummary, SiteBlock

from . import cells
from .adapter import BaseAdapter
from .contact import require_contact
from .fetch import (
    DomainPace,
    HttpFetcher,
    RobotsDisallowedError,
    RobotsUnavailableError,
    RunTooLongError,
    SiteBlockedError,
)
from .ingest import IngestClient
from .run_lock import run_lock
from .settings import Settings
from .settings import settings as default_settings

log = logging.getLogger(__name__)


class PipelineRunner:
    def __init__(
        self,
        settings: Settings | None = None,
    ) -> None:
        self._cfg = settings or default_settings
        self._paces: dict[str, DomainPace] = {}

    def run(
        self,
        adapter: BaseAdapter,
        *,
        dry_run: bool = False,
        force: bool = False,
        trigger: str = "MANUAL",
    ) -> RunSummary:
        """Pokrece punu crawl runu za adapter. Blokira dok se ne zavrsi.

        Bez stvarnog kontakta i potvrdjenog domena dize `LiveScrapingBlockedError` pre
        ijednog zahteva, pa i pre otvaranja rune na API-ju. Vazi i za `dry_run`: on samo ne
        upisuje u bazu, a sajt stvarno obilazi.
        """
        require_contact(self._cfg.contact_email)
        with run_lock(adapter.source_slug):
            return asyncio.run(
                self._run_async(adapter, dry_run=dry_run, force=force, trigger=trigger)
            )

    async def _run_async(
        self,
        adapter: BaseAdapter,
        *,
        dry_run: bool,
        force: bool,
        trigger: str,
    ) -> RunSummary:
        source_slug = adapter.source_slug
        allowed = adapter.allowed_domains
        t_start = time.monotonic()

        created = updated = unchanged = failed = 0
        offers: list[OfferIn] = []
        warnings: list[str] = []
        warning_count = 0
        error_msg: str | None = None
        pages_fetched = 0
        failed_pages: list[str] = []
        site_block: SiteBlock | None = None
        counts = CellCounts()

        with IngestClient(self._cfg) as ingest:
            run = ingest.start_run(source_slug, trigger)
            run_id = run.run_id

            try:
                async with HttpFetcher(allowed, self._cfg, self._paces) as fetcher:
                    # Provjera robots.txt za sve domene izvora
                    for domain in allowed:
                        url = f"https://{domain}/"
                        allowed_by_robots = await fetcher.check_robots(url)
                        if fetcher.blocked:
                            raise fetcher.blocked
                        if not allowed_by_robots:
                            refusal = fetcher.robots_refusal(url)
                            if isinstance(refusal, RobotsUnavailableError):
                                raise refusal
                            raise RobotsDisallowedError(f"{refusal}. Isključiti izvor.")

                    limit_s = run.time_limit_s(fetcher.delay_s(allowed))
                    deadline = asyncio.timeout(limit_s)
                    try:
                        with cells.counting() as counts:
                            async with deadline:
                                async for offer in adapter.scrape(fetcher):
                                    offers.append(offer)
                    except TimeoutError as exc:
                        if not deadline.expired():
                            raise
                        raise RunTooLongError(
                            f"krug je prekinut posle {limit_s / 60:.0f} min, koliko najduze sme da "
                            f"traje; procitano strana: {fetcher.pages_fetched}, nista nije upisano"
                        ) from exc
                    finally:
                        pages_fetched = fetcher.pages_fetched
                        failed_pages = fetcher.failed_pages
                    if fetcher.blocked:  # i kad bi adapter gresku progutao
                        raise fetcher.blocked

                # Upis pocinje tek kad je ceo krug procitan i proveren: pogresna cena koja je
                # vec upisana se vidi u pretrazi, ma kakav status krug posle dobio.
                offers, warnings = _without_repeated(offers)
                warning_count = len(warnings)
                problems = ingest.check_run(run_id, RunMetrics.of(offers, counts))
                if problems and not force:
                    status = "SUSPECT"
                    error_msg = "; ".join(problems)
                    log.warning("Runa #%d nije upisana: %s", run_id, error_msg)
                else:
                    for number, batch in enumerate(batched(offers, self._cfg.batch_size)):
                        result = ingest.send_batch(
                            run_id, list(batch), dry_run=dry_run, batch_key=str(number)
                        )
                        created += result.created
                        updated += result.updated
                        unchanged += result.unchanged
                        failed += result.failed
                        warnings += result.warnings
                        warning_count += result.warning_count
                    status = "OK"

            except SiteBlockedError as exc:
                status = "FAILED"
                error_msg = str(exc)
                site_block = exc.block
                log.error("Runa #%d prekinuta: %s", run_id, exc)
            except (RobotsDisallowedError, RunTooLongError) as exc:
                status = "FAILED"
                error_msg = str(exc)
                log.error("Runa #%d prekinuta: %s", run_id, exc)
            except Exception as exc:
                status = "FAILED"
                error_msg = str(exc)
                log.exception("Runa #%d neocekivana greska", run_id)

            duration = time.monotonic() - t_start
            total_completeness = sum(offer.completeness_score() for offer in offers)
            avg_completeness = total_completeness / len(offers) if offers else 0.0

            summary = RunSummary(
                run_id=run_id,
                source_slug=source_slug,
                status=status,
                pages_fetched=pages_fetched,
                failed_pages=failed_pages,
                items_found=len(offers),
                items_created=created,
                items_updated=updated,
                items_unchanged=unchanged,
                items_failed=failed,
                warnings=warnings[:50],
                warning_count=warning_count,
                duration_seconds=round(duration, 2),
                avg_completeness=round(avg_completeness, 3),
                error_message=error_msg,
                site_block=site_block,
                cells=counts,
                # Probni krug nista ne upisuje, pa bi `force` ugasio ceo katalog.
                force=force and not dry_run,
            )

            final = ingest.finish_run(run_id, summary)
            if final["status"] != summary.status:
                summary.error_message = final["message"]
            summary.status = final["status"]
            summary.items_expired = final["items_expired"]

        return summary


def _without_repeated(offers: list[OfferIn]) -> tuple[list[OfferIn], list[str]]:
    """Od ponuda sa istim `external_id` ostaje prva. Upis druge bi termine i cene prve proglasio
    nestalim, i to svaki dan ponovo. Kad se razlikuju, nesto je izgubljeno, pa ide upozorenje."""
    kept: dict[str, OfferIn] = {}
    warnings = []
    for offer in offers:
        first = kept.setdefault(offer.external_id, offer)
        if first is not offer and first.content_hash() != offer.content_hash():
            warnings.append(
                f"{offer.external_id}: dva puta u istom krugu sa razlicitim podacima, "
                f"druga nije upisana (termina: {len(offer.departures)})"
            )
            log.warning("%s: %s", offer.source_slug, warnings[-1])
    return list(kept.values()), warnings
