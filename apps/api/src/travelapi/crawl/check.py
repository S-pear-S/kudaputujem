"""Da li krug izgleda pokvareno, pre nego što se išta upiše.

Kad sajt promeni izgled, adapter može da čita pogrešnu kolonu i da vrati pun katalog sa
pogrešnim cenama. SUSPECT pri zatvaranju kruga tada kasni, jer su cene već upisane. Pragovi
su u `config.py`, a obrazloženje u docs/design/osvezavanje-v1.md, odeljak 4.
"""

from __future__ import annotations

import logging

import psycopg
from psycopg.types.json import Jsonb
from travelcore.models import CellCounts, RunMetrics

from .. import db
from ..config import settings
from ..errors import NotFoundError

log = logging.getLogger(__name__)


def check(run_id: int, metrics: RunMetrics) -> list[str]:
    """Razlozi zbog kojih krug ne treba upisati. Pamti zbir, da bi sledeći krug imao s čim."""
    with db.transaction() as conn:
        row = conn.execute(
            "UPDATE crawl_run SET stats = stats || %(stats)s WHERE id = %(id)s RETURNING source_id",
            {"id": run_id, "stats": Jsonb({"metrics": metrics.model_dump(mode="json")})},
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Runda {run_id}", "run_not_found")
        problems = _problems(metrics, _previous(conn, row["source_id"], run_id))
    if problems:
        log.warning("Runda %d izgleda pokvareno: %s", run_id, "; ".join(problems))
    return problems


def _previous(
    conn: psycopg.Connection[db.Row], source_id: int, run_id: int
) -> RunMetrics | None:
    row = conn.execute(
        """
        SELECT stats -> 'metrics' AS metrics FROM crawl_run
        WHERE source_id = %(source_id)s AND id <> %(run_id)s AND status = 'OK'
          AND stats -> 'metrics' IS NOT NULL
        ORDER BY started_at DESC LIMIT 1
        """,
        {"source_id": source_id, "run_id": run_id},
    ).fetchone()
    return RunMetrics.model_validate(row["metrics"]) if row else None


def _problems(now: RunMetrics, before: RunMetrics | None) -> list[str]:
    problems = []

    usual = _no_price_ratio(before) if before else 0.0
    if _no_price_ratio(now) > usual + settings.check_no_price_increase:
        problems.append(
            f"ponuda bez cene: {now.offers_without_price} od {now.offers}, ranije {usual:.0%}"
        )
    problems.extend(_lost_cells(now.cells, before.cells if before else None))
    if before is None:
        return problems

    # Tacno pola se stvarno dogodi (cena za jednu umesto za dve osobe, svaki drugi termin), pa i
    # ono znaci pokvaren krug.
    if before.departures and now.departures <= before.departures * (
        1 - settings.check_departures_drop
    ):
        problems.append(f"termina: {before.departures} ranije, {now.departures} sada")

    for currency, old in before.average_price.items():
        new = now.average_price.get(currency)
        if new is None:
            problems.append(f"nijedna cena u valuti {currency}, ranije ih je bilo")
        elif old and abs(new - old) / old >= settings.check_price_change:
            problems.append(f"prosečna cena {currency}: {old} ranije, {new} sada")
    return problems


def _no_price_ratio(metrics: RunMetrics) -> float:
    return metrics.offers_without_price / metrics.offers if metrics.offers else 0.0


def _lost_cells(now: CellCounts | None, before: CellCounts | None) -> list[str]:
    """Ćelije i kolone koje adapter nije pročitao, kao `offers_without_price`: odnos sme da
    poraste najviše za isti prag. Krug pre brojanja nema `cells`, pa je njegova osnova nula;
    bez `cells` u ovom krugu (stari skreper) nema ni provere."""
    if now is None:
        return []
    before = before or CellCounts()
    checks = [
        (
            "ćelija sa ciframa bez cene",
            (now.unread_price_cells, now.price_cells),
            (before.unread_price_cells, before.price_cells),
        ),
        (
            "kolona bez termina",
            (now.undated_columns, now.columns),
            (before.undated_columns, before.columns),
        ),
    ]
    problems = []
    for name, (lost, read), (lost_before, read_before) in checks:
        usual = _ratio(lost_before, read_before)
        if _ratio(lost, read) > usual + settings.check_no_price_increase:
            problems.append(f"{name}: {lost} od {lost + read}, ranije {usual:.0%}")
    return problems


def _ratio(lost: int, read: int) -> float:
    return lost / (lost + read) if lost + read else 0.0
