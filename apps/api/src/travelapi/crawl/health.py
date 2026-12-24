"""Stanje izvora iz poslednjih krugova, i komanda koja ga ispisuje.

    cd apps/api && python -m travelapi.crawl.health            # samo ispis
    cd apps/api && python -m travelapi.crawl.health --notify   # i uzbuna, ako je stanje novo

Izlaz je 1 kad bar jedan uključen izvor nije OK. Sa `--notify` se pokreće po rasporedu: izvor koji
48 sati nema dobar krug ne mora da ima nijedan događaj koji bi uzbunu pokrenuo sam.

| Stanje | Kad |
|---|---|
| FAILING | poslednji krug je pao, sajt nas je odbio, ili 48 sati nema dobrog kruga |
| DEGRADED | poslednji krug je SUSPECT; ili je dobar, ali sa mnogo palih stranica ili manje ponuda |
| OK | ništa od toga |
| UNKNOWN | još nema nijednog završenog kruga |
| DISABLED | izvor je isključen |
"""

from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

import psycopg
from travelcore import safe_logging
from travelcore.enums import ChildAgeVerdict, CrawlStatus, SourceHealth

from .. import db
from ..config import settings

_BELGRADE = ZoneInfo("Europe/Belgrade")


class ProblemCode(StrEnum):
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    SUSPECT = "SUSPECT"
    FAILED_PAGES = "FAILED_PAGES"
    FEWER_OFFERS = "FEWER_OFFERS"
    NO_GOOD_RUN = "NO_GOOD_RUN"


_FAILING = (ProblemCode.BLOCKED, ProblemCode.FAILED, ProblemCode.NO_GOOD_RUN)


@dataclass(frozen=True)
class Problem:
    code: ProblemCode
    text: str
    since: datetime
    # Koji put zaredom; novo odbijanje je nova uzbuna i kad je vrsta problema ista.
    times: int = 1


@dataclass(frozen=True)
class SourceState:
    slug: str
    health: SourceHealth
    last_run_at: datetime | None
    last_success_at: datetime | None
    problems: list[Problem] = field(default_factory=list)
    # Nije upisano, a izvor radi. Ne menja stanje i ne šalje uzbunu.
    reminders: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Run:
    status: CrawlStatus
    started_at: datetime
    finished_at: datetime
    pages_fetched: int
    pages_failed: int
    items_seen: int
    error: str | None


def source_state(conn: psycopg.Connection[db.Row], source_id: int, now: datetime) -> SourceState:
    source = conn.execute(
        "SELECT slug, is_enabled, paused_until, pause_reason, blocked_times, child_age_verdict"
        " FROM source"
        " WHERE id = %(id)s",
        {"id": source_id},
    ).fetchone()
    if source is None:
        raise ValueError(f"izvor {source_id} ne postoji")
    # Prekinut probni krug (CANCELLED) ne govori ništa o izvoru.
    rows = conn.execute(
        """
        SELECT status, started_at, finished_at, pages_fetched, pages_failed, error_message AS error,
               items_created + items_updated + items_unchanged AS items_seen
        FROM crawl_run
        WHERE source_id = %(id)s AND status IN ('OK', 'SUSPECT', 'FAILED')
          AND finished_at IS NOT NULL
        ORDER BY started_at DESC, id DESC LIMIT %(window)s
        """,
        {"id": source_id, "window": settings.history_window},
    ).fetchall()
    runs = [_Run(**{**row, "status": CrawlStatus(row["status"])}) for row in rows]
    ages = conn.execute(
        """
        SELECT s.last_success, s.first_run, s.last_run,
               (SELECT min(r.finished_at) FROM crawl_run r
                WHERE r.source_id = %(id)s AND r.status IN ('SUSPECT', 'FAILED')
                  AND r.finished_at > COALESCE(s.last_success, '-infinity')) AS bad_since
        FROM (
            SELECT max(finished_at) FILTER (WHERE status = 'OK') AS last_success,
                   min(started_at) AS first_run, max(started_at) AS last_run
            FROM crawl_run WHERE source_id = %(id)s
        ) s
        """,
        {"id": source_id},
    ).fetchone()
    if ages is None:  # pragma: no cover — agregat bez GROUP BY uvek vraća jedan red
        raise RuntimeError("starost krugova nije vratila red")

    problems = _problems(runs, ages["bad_since"], ages["last_success"] or ages["first_run"], now)
    if source["paused_until"] is not None:
        blocked = _blocked(source, ages["bad_since"] or now, now)
        # Poslednji krug je pao baš zbog toga, pa se isto ne javlja dvaput.
        problems = [blocked, *(p for p in problems if p.code is not ProblemCode.FAILED)]
    if not source["is_enabled"]:
        health, problems = SourceHealth.DISABLED, []
    elif any(p.code in _FAILING for p in problems):
        health = SourceHealth.FAILING
    elif problems:
        health = SourceHealth.DEGRADED
    else:
        health = SourceHealth.OK if runs else SourceHealth.UNKNOWN
    return SourceState(
        slug=source["slug"],
        health=health,
        last_run_at=ages["last_run"],
        last_success_at=ages["last_success"],
        problems=problems,
        reminders=_reminders(source) if source["is_enabled"] else [],
    )


def _reminders(source: db.Row) -> list[str]:
    if source["child_age_verdict"] != ChildAgeVerdict.UNKNOWN:
        return []
    return ["pravilo za uzrast nije upisano, dete je najviše 11 godina na dan polaska"]


def _blocked(source: db.Row, since: datetime, now: datetime) -> Problem:
    until: datetime = source["paused_until"]
    pause = f"pauza do {local_time(until)}"
    if until <= now:
        pause = f"pauza je istekla {local_time(until)}, čeka se sledeći krug"
    text = f"{source['pause_reason']}; {pause}"
    return Problem(ProblemCode.BLOCKED, text, since, source["blocked_times"])


def _problems(
    runs: list[_Run], bad_since: datetime | None, waiting_since: datetime | None, now: datetime
) -> list[Problem]:
    """`runs` su od najnovijeg. `bad_since` je prvi loš krug posle poslednjeg dobrog, a
    `waiting_since` poslednji dobar krug, ili prvi krug uopšte kad dobrog nije bilo."""
    problems = []
    if runs:
        last = runs[0]
        if last.status is CrawlStatus.OK:
            problems += _weak_run(last, runs[1:])
        else:
            code = ProblemCode.FAILED if last.status is CrawlStatus.FAILED else ProblemCode.SUSPECT
            label = "krug je pao" if code is ProblemCode.FAILED else "krug nije pouzdan"
            reason = " ".join((last.error or "").split())[:300]
            text = f"{label}: {reason}" if reason else label
            problems.append(Problem(code, text, bad_since or last.finished_at))

    limit = timedelta(hours=settings.health_max_hours_without_success)
    if waiting_since is not None and now - waiting_since > limit:
        hours = int((now - waiting_since).total_seconds() // 3600)
        problems.append(
            Problem(
                ProblemCode.NO_GOOD_RUN,
                f"{hours} h bez dobrog kruga; posle {settings.search_max_staleness_hours} h"
                " ponude nestaju iz pretrage",
                waiting_since,
            )
        )
    return problems


def _weak_run(last: _Run, earlier: list[_Run]) -> list[Problem]:
    """Krug je prošao, ali slabije nego inače. Pragovi su blaži od onih za SUSPECT."""
    problems = []
    pages = last.pages_fetched + last.pages_failed
    if pages and last.pages_failed / pages > settings.health_failed_pages_ratio:
        text = f"palo {last.pages_failed} od {pages} stranica"
        problems.append(Problem(ProblemCode.FAILED_PAGES, text, last.finished_at))
    before = next((run.items_seen for run in earlier if run.status is CrawlStatus.OK), None)
    if before and last.items_seen < before * (1 - settings.health_offers_drop):
        text = f"ponuda: {before} u prethodnom dobrom krugu, {last.items_seen} sada"
        problems.append(Problem(ProblemCode.FEWER_OFFERS, text, last.finished_at))
    return problems


def all_states(now: datetime) -> list[SourceState]:
    with db.transaction() as conn:
        ids = conn.execute("SELECT id FROM source ORDER BY slug").fetchall()
        return [source_state(conn, row["id"], now) for row in ids]


def waiting_pairs() -> int:
    """Parovi smeštaja o kojima odlučuje vlasnik. Dok čekaju, isti hotel se vidi kao dva."""
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT count(*) AS total FROM accommodation_proposal WHERE status = 'PENDING'"
        ).fetchone()
    return row["total"] if row else 0


def local_time(moment: datetime | None) -> str:
    return f"{moment.astimezone(_BELGRADE):%d.%m.%Y %H:%M}" if moment else "nikad"


def describe(state: SourceState) -> list[str]:
    success = local_time(state.last_success_at)
    lines = [f"{state.health.value:<9} {state.slug:<30} poslednji dobar krug: {success}"]
    lines += [f"          {p.text} (od {local_time(p.since)})" for p in state.problems]
    lines += [f"          podsetnik: {text}" for text in state.reminders]
    return lines


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stanje izvora iz poslednjih krugova")
    parser.add_argument("--notify", action="store_true", help="pošalji uzbunu ako je stanje novo")
    notify = parser.parse_args(arguments).notify
    states = all_states(datetime.now(UTC))
    for state in states:
        for line in describe(state):
            print(safe_logging.escape(line))
    if pairs := waiting_pairs():
        print(f"Na čekanju parova smeštaja: {pairs} (python -m travelapi.review)")
    if notify:
        from ..alerts import notify_all

        notify_all()
    healthy = (SourceHealth.OK, SourceHealth.UNKNOWN, SourceHealth.DISABLED)
    return 0 if all(state.health in healthy for state in states) else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        raise SystemExit(main())
    finally:
        db.close_pool()
