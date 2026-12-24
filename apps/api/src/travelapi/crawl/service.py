"""Životni ciklus jedne runde skrepovanja.

## Zašto postoji SUSPECT status

Skreper koji baci grešku je lako primetiti. Skreper koji tiho vrati 40 umesto 3000 ponuda
je katastrofa, jer bi deaktivirao 2960 ispravnih ponuda i korisnik bi video praznu pretragu.
Zato se svaka runda poredi sa prosekom prethodnih; ako je znatno ispod, runda se označi kao
SUSPECT i **ništa se ne deaktivira**. Podaci ostaju stari, ali tačni. Vidi §4.6.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb
from travelcore.enums import CrawlStatus

from .. import alerts, db
from ..common.from_db import from_db
from ..config import settings
from ..errors import BadRequestError, ConflictError, NotFoundError
from ..response_cache import data_changed
from . import pause
from .health import source_state
from .models import FinishRunRequest, FinishRunResponse, StartRunRequest, StartRunResponse

log = logging.getLogger(__name__)

# Viđena je i ponuda čiji se sadržaj nije promenio.
_ITEMS_SEEN = "items_created + items_updated + items_unchanged"


@dataclass(frozen=True)
class SourceRow:
    id: int
    agency_id: int
    slug: str
    crawl_delay_ms: int
    max_concurrency: int
    requires_browser: bool
    #: Prazno samo kod isključenog izvora (CHECK u V35).
    expected_min_items: int | None
    robots_allowed: bool
    is_enabled: bool
    config: dict[str, Any]
    base_url: str
    link_domains: list[str]
    max_run_minutes: int


def find_source(slug: str) -> SourceRow:
    with db.transaction() as conn:
        row = conn.execute(
            """
            SELECT id, agency_id, slug, crawl_delay_ms, max_concurrency, requires_browser,
                   expected_min_items, robots_allowed, is_enabled, config, base_url,
                   link_domains, max_run_minutes
            FROM source WHERE slug = %(slug)s
            """,
            {"slug": slug},
        ).fetchone()

    if row is None:
        raise NotFoundError(f"Izvor '{slug}'", "source_not_found")

    return SourceRow(
        id=row["id"],
        agency_id=row["agency_id"],
        slug=row["slug"],
        crawl_delay_ms=row["crawl_delay_ms"],
        max_concurrency=row["max_concurrency"],
        requires_browser=row["requires_browser"],
        expected_min_items=row["expected_min_items"],
        robots_allowed=row["robots_allowed"],
        is_enabled=row["is_enabled"],
        config=row["config"],
        base_url=row["base_url"],
        link_domains=row["link_domains"],
        max_run_minutes=row["max_run_minutes"],
    )


def enabled_sources() -> list[str]:
    """Najduže bez dobrog kruga ide prvi: ako se dnevni krug prekine, sutra ne kasni isti izvor."""
    with db.transaction() as conn:
        rows = conn.execute(
            "SELECT slug FROM source WHERE is_enabled ORDER BY last_success_at NULLS FIRST, slug"
        ).fetchall()
    return [row["slug"] for row in rows]


def start(request: StartRunRequest) -> StartRunResponse:
    source = find_source(request.source_slug)

    if not source.is_enabled:
        raise BadRequestError(f"Izvor '{source.slug}' je isključen")
    if not source.robots_allowed:
        raise BadRequestError(f"robots.txt izvora '{source.slug}' ne dozvoljava skrepovanje")

    if reason := pause.paused_sources().get(source.slug):
        raise ConflictError(f"Izvor '{source.slug}' je pauziran: {reason}", "source_paused")

    with db.transaction() as conn:
        # Red izvora se zaključava prvi, pa dva istovremena pokretanja idu jedno za drugim.
        conn.execute(
            "UPDATE source SET last_run_at = now(), updated_at = now() WHERE id = %(id)s",
            {"id": source.id},
        )
        interrupted = _close_interrupted(conn, source.id)
        inserted = conn.execute(
            """
            INSERT INTO crawl_run (source_id, status, trigger_kind, scraper_version)
            VALUES (%(source_id)s, 'RUNNING', %(trigger_kind)s, %(version)s)
            RETURNING id
            """,
            {
                "source_id": source.id,
                "trigger_kind": request.trigger_kind,
                "version": request.scraper_version,
            },
        ).fetchone()
        if inserted is None:  # pragma: no cover — RETURNING id posle uspešnog INSERT-a ne izostaje
            raise RuntimeError("INSERT ... RETURNING id nije vratio red")
        run_id: int = inserted["id"]
        last_good = conn.execute(
            """
            SELECT pages_fetched + pages_failed AS pages FROM crawl_run
            WHERE source_id = %(source_id)s AND status = 'OK'
            ORDER BY started_at DESC LIMIT 1
            """,
            {"source_id": source.id},
        ).fetchone()

    if interrupted:
        log.warning("Izvor %s: zatvorene prekinute runde %s", source.slug, interrupted)
        alerts.notify(source.id)
    log.info("Runda %d pokrenuta za izvor %s", run_id, source.slug)

    return StartRunResponse(
        run_id=run_id,
        source_id=source.id,
        source_slug=source.slug,
        crawl_delay_ms=source.crawl_delay_ms,
        max_concurrency=source.max_concurrency,
        requires_browser=source.requires_browser,
        config=source.config,
        max_run_minutes=source.max_run_minutes,
        usual_pages=last_good["pages"] if last_good else None,
    )


def _close_interrupted(conn: psycopg.Connection[db.Row], source_id: int) -> list[int]:
    """Zatvara krugove koje je pad ostavio otvorene, kao neuspele. Nijedna ponuda se ne gasi.

    Skreper ne pokreće krug dok prethodni radi (`travelscrape.core.run_lock`). Ako je zatvoren
    krug ipak živ na drugom računaru, njegov dalji upis se odbija (`require_running`).
    """
    rows = conn.execute(
        """
        UPDATE crawl_run SET status = 'FAILED', finished_at = now(),
            error_message = 'Krug je prekinut pre kraja (proces je pao ili je ugašen)'
        WHERE source_id = %(source_id)s AND status = 'RUNNING'
        RETURNING id
        """,
        {"source_id": source_id},
    ).fetchall()
    return sorted(row["id"] for row in rows)


def require_running(run_id: int, status: str) -> None:
    if status != CrawlStatus.RUNNING:
        raise ConflictError(f"Runda {run_id} je već zatvorena ({status})", "run_closed")


def finish(run_id: int, request: FinishRunRequest) -> FinishRunResponse:
    with db.transaction() as conn:
        row = conn.execute(
            f"SELECT source_id, status, started_at, {_ITEMS_SEEN} AS items_seen FROM crawl_run "
            "WHERE id = %(id)s FOR UPDATE",  # nosec B608  # umeće se samo konstanta iz ovog fajla
            {"id": run_id},
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Runda {run_id}", "run_not_found")
        require_running(run_id, row["status"])

        source_id: int = row["source_id"]
        started_at: datetime = row["started_at"]
        items_seen: int = row["items_seen"]

        requested_status = from_db(
            CrawlStatus,
            request.status,
            default=CrawlStatus.OK,
            table="crawl_run",
            column="status (iz zahteva skrepera)",
        )
        if requested_status is None:  # request.status je uvek str, ovo se ne dešava
            requested_status = CrawlStatus.OK

        suspect = (
            not request.force
            and requested_status is CrawlStatus.OK
            and (
                _too_many_failed_pages(request)
                or _is_suspiciously_low(conn, source_id, run_id, items_seen)
            )
        )

        final_status: CrawlStatus
        if requested_status is not CrawlStatus.OK:
            final_status = requested_status
        elif suspect:
            final_status = CrawlStatus.SUSPECT
        else:
            final_status = CrawlStatus.OK

        expired = (
            _expire_unseen(conn, source_id, started_at, request.failed_pages)
            if final_status is CrawlStatus.OK
            else 0
        )

        conn.execute(
            """
            UPDATE crawl_run SET
                status = %(status)s, finished_at = now(), pages_fetched = %(pages)s,
                pages_failed = %(pages_failed)s,
                items_found = %(found)s, items_failed = %(failed)s, items_expired = %(expired)s,
                error_message = %(error)s, stats = stats || %(stats)s
            WHERE id = %(id)s
            """,
            {
                "id": run_id,
                "status": final_status.value,
                "pages": request.pages_fetched,
                "pages_failed": len(request.failed_pages),
                "found": request.items_found,
                "failed": request.items_failed,
                "expired": expired,
                "error": request.error_message,
                "stats": Jsonb({**request.stats, "failed_pages": request.failed_pages}),
            },
        )

        pause.after_run(conn, source_id, final_status, request.site_block)
        _update_source_health(conn, source_id, final_status)
        if final_status is CrawlStatus.OK:
            data_changed(conn)

    alerts.notify(source_id)
    message = _finish_message(final_status, expired, items_seen, len(request.failed_pages))
    log.info("Runda %d završena: %s (%s)", run_id, final_status.value, message)
    return FinishRunResponse(
        run_id=run_id, status=final_status.value, items_expired=expired, message=message
    )


def _too_many_failed_pages(request: FinishRunRequest) -> bool:
    failed = len(request.failed_pages)
    total = request.pages_fetched + failed
    return total > 0 and failed / total > settings.suspect_failed_pages_ratio


def _is_suspiciously_low(
    conn: psycopg.Connection[db.Row], source_id: int, run_id: int, items_seen: int
) -> bool:
    """Poredi sa prosekom poslednjih rundi, ne sa nulom."""
    expected_row = conn.execute(
        "SELECT expected_min_items FROM source WHERE id = %(id)s", {"id": source_id}
    ).fetchone()
    # Prazno kad nije upisano: tada je dovoljna jedna ponuda.
    expected_min_items: int = (expected_row and expected_row["expected_min_items"]) or 1

    if items_seen < expected_min_items:
        return True

    avg_row = conn.execute(
        f"""
        SELECT AVG(items_seen) AS avg
        FROM (
            SELECT {_ITEMS_SEEN} AS items_seen FROM crawl_run
            WHERE source_id = %(source_id)s AND id <> %(run_id)s AND status = 'OK'
            ORDER BY started_at DESC LIMIT %(window)s
        ) recent
        """,  # nosec B608  # umeće se samo konstanta iz ovog fajla
        {"source_id": source_id, "run_id": run_id, "window": settings.history_window},
    ).fetchone()
    average = avg_row["avg"] if avg_row else None
    if average is None:
        return False  # prva runda nema sa čim da se poredi

    # Tacno pola je vec pad: tako izgleda katalog kome nedostaje jedna od dve strane.
    return items_seen <= float(average) * settings.suspect_ratio


def _expire_unseen(
    conn: psycopg.Connection[db.Row],
    source_id: int,
    started_at: datetime,
    failed_pages: list[str],
) -> int:
    """Gasi ponude koje krug nije video i beleži kad su njihovi termini, cene i doplate nestali."""
    row = conn.execute(
        """
        WITH expired AS (
            UPDATE offer SET is_active = FALSE, updated_at = now()
            WHERE source_id = %(source_id)s AND is_active AND last_seen_at < %(started_at)s
              AND url <> ALL(%(failed_pages)s::text[])
            RETURNING id
        ), gone AS (
            UPDATE departure d SET gone_at = now(), updated_at = now()
            FROM expired WHERE d.offer_id = expired.id AND d.gone_at IS NULL
            RETURNING d.id
        ), closed AS (
            UPDATE price_history h SET valid_to = now()
            FROM gone WHERE h.departure_id = gone.id AND h.valid_to IS NULL
        ), closed_surcharges AS (
            UPDATE surcharge_history h SET valid_to = now()
            FROM expired WHERE h.offer_id = expired.id AND h.valid_to IS NULL
        )
        SELECT count(*) AS total FROM expired
        """,
        {"source_id": source_id, "started_at": started_at, "failed_pages": failed_pages},
    ).fetchone()
    if row is None:  # pragma: no cover — agregat bez GROUP BY uvek vraća jedan red
        raise RuntimeError("gašenje ponuda nije vratilo red")
    total: int = row["total"]
    return total


def _update_source_health(
    conn: psycopg.Connection[db.Row], source_id: int, status: CrawlStatus
) -> None:
    health = source_state(conn, source_id, datetime.now(UTC)).health
    conn.execute(
        """
        UPDATE source SET
            health_status = %(health)s,
            last_success_at = CASE WHEN %(is_ok)s THEN now() ELSE last_success_at END,
            updated_at = now()
        WHERE id = %(id)s
        """,
        {"id": source_id, "health": health.value, "is_ok": status is CrawlStatus.OK},
    )


def _finish_message(
    status: CrawlStatus, expired: int, items_seen: int, pages_failed: int
) -> str:
    if status is CrawlStatus.OK:
        return f"Runda uspešna. Deaktivirano {expired} ponuda koje više nisu na sajtu."
    if status is CrawlStatus.SUSPECT:
        return (
            f"Runda nije pouzdana: viđeno {items_seen} ponuda, palo {pages_failed} stranica. "
            "Ništa nije deaktivirano. Proveri adapter, pa pokreni sa force=true ako je pad stvaran."
        )
    return f"Runda završena sa statusom {status.value}."
