"""Dnevni krug: svi ukljuceni izvori jedan za drugim, pa zagrevanje kesa i uzbune.

Pokrece ga raspored na serveru (docs/RASPORED.md). Izvor koji padne ne zaustavlja ostale.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from travelcore.models import RunSummary

from . import registry
from .contact import require_contact
from .ingest import IngestClient
from .pipeline import PipelineRunner
from .run_lock import run_lock
from .settings import Settings

log = logging.getLogger(__name__)

# Isto ime ne moze da ima nijedan izvor, jer slug nema donju crtu.
_LOCK = "svi_izvori"
_HEALTHY = ("OK", "UNKNOWN", "DISABLED")


@dataclass
class DailyReport:
    runs: dict[str, str] = field(default_factory=dict)
    failed: list[str] = field(default_factory=list)
    cache: str = ""
    cache_ok: bool = False
    health: list[str] = field(default_factory=list)
    healthy: bool = False

    @property
    def ok(self) -> bool:
        return bool(self.runs) and not self.failed and self.cache_ok and self.healthy

    def lines(self) -> list[str]:
        runs = [f"krug    {slug}: {text}" for slug, text in self.runs.items()]
        return [
            *(runs or ["krug    nijedan izvor nije ukljucen"]),
            f"kes     {self.cache}",
            *(f"stanje  {line}" for line in self.health),
        ]


def crawl_all(cfg: Settings) -> DailyReport:
    """Bez stvarnog kontakta i potvrdjenog domena dize `LiveScrapingBlockedError` pre ijednog
    zahteva, i ka sajtovima i ka nasem API-ju."""
    require_contact(cfg.contact_email)
    report = DailyReport()
    with run_lock(_LOCK), IngestClient(cfg) as api:
        # Jedan runner za sve: pamti razmak po domenu i izmedju dva izvora na istom sajtu.
        runner = PipelineRunner(cfg)
        slugs, paused = api.enabled_sources()
        for slug in slugs:
            _crawl(runner, slug, report)
        for slug, reason in paused.items():
            report.runs[slug] = f"PRESKOCEN ({reason})"
        try:
            _wait_for_cache(api, cfg, report)
        finally:  # uzbune idu i kad kes nije proveren
            _notify(api, report)
    return report


def _crawl(runner: PipelineRunner, slug: str, report: DailyReport) -> None:
    try:
        summary = runner.run(registry.get(slug), trigger="SCHEDULED")
    except Exception as exc:
        log.exception("Krug za %s nije pokrenut ili nije zavrsen", slug)
        report.failed.append(slug)
        report.runs[slug] = f"FAILED ({exc})"
        return
    if summary.status != "OK":
        report.failed.append(slug)
    reason = f" ({summary.error_message})" if summary.error_message else ""
    notes = _lost(summary) + _warnings(summary) + reason
    report.runs[slug] = f"{summary.status}, ponuda: {summary.items_found}{notes}"


def _lost(summary: RunSummary) -> str:
    """Cena izgubljena u tabeli ne ostavlja ponudu bez cene, pa se navodi posebno."""
    counts = summary.cells
    if counts is None or not counts.lost:
        return ""
    parts = []
    if counts.unread_price_cells:
        parts.append(f"neprocitanih celija sa cenom: {counts.unread_price_cells}")
    if counts.undated_columns:
        parts.append(f"kolona bez termina: {counts.undated_columns}")
    return ", " + ", ".join(parts)


def _warnings(summary: RunSummary) -> str:
    """Prva dva stoje ovde, a sva su u logu API-ja i u `crawl_run.stats`."""
    if not summary.warning_count:
        return ""
    return f", upozorenja: {summary.warning_count} ({'; '.join(summary.warnings[:2])})"


def _wait_for_cache(api: IngestClient, cfg: Settings, report: DailyReport) -> None:
    """Kes greje sam API, jer je u njegovoj memoriji; ovde se samo ceka da zavrsi."""
    deadline = time.monotonic() + cfg.cache_warm_timeout_s
    while (warm := api.cache_is_warm()) is False:
        if time.monotonic() >= deadline:
            report.cache = f"nije zagrejan za {cfg.cache_warm_timeout_s:.0f} s"
            return
        time.sleep(cfg.cache_warm_poll_s)
    report.cache_ok = True
    report.cache = "zagrejan" if warm else "zagrevanje je iskljuceno u API-ju"


def _notify(api: IngestClient, report: DailyReport) -> None:
    states = api.notify_health()
    report.healthy = all(state["health"] in _HEALTHY for state in states)
    for state in states:
        problems = "; ".join(state["problems"])
        line = f"{state['source_slug']}: {state['health']}"
        report.health.append(f"{line} ({problems})" if problems else line)
