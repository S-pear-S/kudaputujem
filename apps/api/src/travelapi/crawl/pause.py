"""Pauza izvora koji nas je odbio (403, 429 ili `Retry-After`), i komanda koja je skida.

    cd apps/api && python -m travelapi.crawl.pause                 # koji su pauzirani
    cd apps/api && python -m travelapi.crawl.pause --resume <slug>  # skini pauzu

Prvo odbijanje pauzira 24 sata, a svako sledeće zaredom duplo duže, do 7 dana. Ako sajt u
`Retry-After` traži više, važi njegovo. Dok pauza traje, krug ne može da se pokrene ni ručno.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime, timedelta

import psycopg
from travelcore.enums import CrawlStatus
from travelcore.models import SiteBlock

from .. import db
from ..config import settings
from .health import local_time


def after_run(
    conn: psycopg.Connection[db.Row], source_id: int, status: CrawlStatus, block: SiteBlock | None
) -> None:
    """Na kraju svakog kruga, u istoj transakciji."""
    if block is None:
        # Pao iz drugog razloga ne znači da nas sajt opet prima, pa broj odbijanja ostaje.
        answered = status in (CrawlStatus.OK, CrawlStatus.SUSPECT)
        conn.execute(
            """
            UPDATE source SET paused_until = NULL, pause_reason = NULL,
                blocked_times = CASE WHEN %(answered)s THEN 0 ELSE blocked_times END
            WHERE id = %(id)s
            """,
            {"id": source_id, "answered": answered},
        )
        return
    row = conn.execute(
        "UPDATE source SET blocked_times = blocked_times + 1 WHERE id = %(id)s"
        " RETURNING blocked_times",
        {"id": source_id},
    ).fetchone()
    if row is None:  # pragma: no cover — krug ne može da postoji bez izvora
        raise RuntimeError("izvor ne postoji")
    times: int = row["blocked_times"]
    conn.execute(
        "UPDATE source SET paused_until = %(until)s, pause_reason = %(reason)s WHERE id = %(id)s",
        {
            "id": source_id,
            "until": datetime.now(UTC) + pause_length(times, block.retry_after_s),
            "reason": _reason(block, times),
        },
    )


def pause_length(times: int, retry_after_s: int | None) -> timedelta:
    """`times` je koje je ovo odbijanje zaredom, od 1."""
    doubled = settings.pause_first_hours * 2 ** min(times - 1, 16)
    ours = timedelta(hours=min(doubled, settings.pause_max_hours))
    longest = timedelta(hours=settings.pause_max_retry_after_hours)
    return max(ours, min(timedelta(seconds=retry_after_s or 0), longest))


def _reason(block: SiteBlock, times: int) -> str:
    reason = f"sajt nas je odbio: {block.status}"
    if block.retry_after_s is not None:
        reason += f", traži pauzu od {block.retry_after_s} s"
    return f"{reason}, {times}. put zaredom" if times > 1 else reason


def paused_sources() -> dict[str, str]:
    """Uključeni izvori čija pauza još traje, sa razlogom i krajem pauze."""
    with db.transaction() as conn:
        rows = conn.execute(
            """
            SELECT slug, pause_reason, paused_until FROM source
            WHERE is_enabled AND paused_until > now() ORDER BY slug
            """
        ).fetchall()
    return {
        row["slug"]: f"{row['pause_reason']}; pauza do {local_time(row['paused_until'])}"
        for row in rows
    }


def resume(slug: str) -> bool:
    """Skida pauzu i broji odbijanja od početka. `False` ako izvor nije pauziran."""
    with db.transaction() as conn:
        row = conn.execute(
            """
            UPDATE source SET paused_until = NULL, pause_reason = NULL, blocked_times = 0
            WHERE slug = %(slug)s AND paused_until IS NOT NULL RETURNING id
            """,
            {"slug": slug},
        ).fetchone()
    return row is not None


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Izvori pauzirani jer nas je sajt odbio")
    parser.add_argument("--resume", metavar="SLUG", help="skini pauzu sa izvora")
    slug = parser.parse_args(arguments).resume
    if slug is None:
        for name, reason in paused_sources().items():
            print(f"{name}: {reason}")
        return 0
    if not resume(slug):
        print(f"Izvor '{slug}' ne postoji ili nije pauziran", file=sys.stderr)
        return 1
    print(f"Pauza je skinuta: {slug}. Obilazi ga sledeći krug.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    finally:
        db.close_pool()
