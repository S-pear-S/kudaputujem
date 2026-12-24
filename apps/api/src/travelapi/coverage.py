"""Izveštaj o pokrivenosti: šta posetilac danas može da nađe i šta traži a ne nalazi.

    cd apps/api && python -m travelapi.coverage          # ispis za čoveka
    cd apps/api && python -m travelapi.coverage --json   # isti podaci za program

Samo čita bazu (transakcija je READ ONLY). Važeća ponuda je ona koju pretraga danas prikazuje kao
aktivnu: uslov je uvezen iz `search/service.py`, ne prepisan. Uputstvo: `docs/POKRIVENOST.md`.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import date
from typing import Any

import psycopg

from . import db
from .config import settings
from .search.router import today_in_belgrade
from .search.service import DEPARTURE_STATE, FROM_BASE, NOT_ONLY_TRANSPORT, VISIBLE

#: Koliko mesta staje u spisak pretraga bez rezultata.
_TOP_MISSES = 20

# Jedan red po važećem terminu. Cena je iz indeksa, za bilo koji broj odraslih: pretraga za dvoje
# može da ima više ponuda bez cene, jer gleda samo cenu za dvoje.
_VALID = f"""
    WITH valid AS MATERIALIZED (
        SELECT o.id AS offer_id, o.title, o.url, o.accommodation_id, a.name AS agency,
               dest.name_sr AS destination, to_char(d.start_date, 'YYYY-MM') AS month,
               EXISTS (
                   SELECT 1 FROM departure_price_index i WHERE i.departure_id = d.id
               ) AS priced
        {FROM_BASE} {DEPARTURE_STATE}
        LEFT JOIN destination dest ON dest.id = o.destination_id
        WHERE st.state = 'ACTIVE' AND {VISIBLE} AND {NOT_ONLY_TRANSPORT}
    )
"""

_TOTALS = f"""
    {_VALID}
    SELECT count(DISTINCT offer_id) AS offers, count(DISTINCT agency) AS agencies,
           count(DISTINCT accommodation_id) AS accommodations
    FROM valid
"""

# Ponuda sa polascima u dva meseca broji se u oba, pa zbir redova sme da bude veći od ukupnog.
_OFFERS = f"""
    {_VALID}
    SELECT agency, destination, month, count(DISTINCT offer_id) AS offers
    FROM valid GROUP BY agency, destination, month
    ORDER BY agency, destination NULLS LAST, month
"""

_SHARED = f"""
    {_VALID}
    SELECT acc.id, acc.name, min(v.destination) AS destination,
           array_agg(DISTINCT v.agency ORDER BY v.agency) AS agencies,
           count(DISTINCT v.offer_id) AS offers
    FROM valid v JOIN accommodation acc ON acc.id = v.accommodation_id
    GROUP BY acc.id, acc.name HAVING count(DISTINCT v.agency) >= 2
    ORDER BY count(DISTINCT v.agency) DESC, acc.name, acc.id
"""

_UNPRICED = f"""
    {_VALID}
    SELECT offer_id, agency, title, url FROM valid
    GROUP BY offer_id, agency, title, url HAVING NOT bool_or(priced)
    ORDER BY agency, title, offer_id
"""

# Svi klikovi, i na ponude koje više ne važe.
_CLICKS = """
    SELECT a.name AS agency,
           to_char(k.created_at AT TIME ZONE 'Europe/Belgrade', 'YYYY-MM') AS month,
           count(*) AS clicks
    FROM offer_click k JOIN agency a ON a.id = k.agency_id
    GROUP BY a.id, a.name, month ORDER BY month DESC, clicks DESC, agency
"""

_MISSES = """
    SELECT dest.name_sr AS destination, dest.slug, sum(m.searches)::bigint AS searches,
           max(m.day) AS last_day
    FROM search_miss m JOIN destination dest ON dest.id = m.destination_id
    GROUP BY dest.id, dest.name_sr, dest.slug
    ORDER BY searches DESC, last_day DESC, dest.slug
    LIMIT %(top)s
"""


def read(today: date) -> dict[str, Any]:
    args = {
        "today": today,
        "max_staleness_hours": settings.search_max_staleness_hours,
        "expired_days": settings.expired_shown_days,
        "sold_out_days": settings.sold_out_shown_days,
    }
    with db.transaction() as conn:
        # Svi brojevi su iz istog trenutka, i kad upis ponuda teče.
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        (totals,) = _rows(conn, _TOTALS, args)
        return {
            "day": today,
            "database": f"{conn.info.dbname} na {conn.info.host}:{conn.info.port}",
            **totals,
            "offers_by_month": _rows(conn, _OFFERS, args),
            "shared_accommodations": _rows(conn, _SHARED, args),
            "unpriced_offers": _rows(conn, _UNPRICED, args),
            "clicks": _rows(conn, _CLICKS, {}),
            "searches_without_result": _rows(conn, _MISSES, {"top": _TOP_MISSES}),
        }


def _rows(conn: psycopg.Connection[db.Row], query: str, args: dict[str, object]) -> list[db.Row]:
    return conn.execute(query.encode(), args).fetchall()


def _table(title: str, header: Sequence[str], rows: list[list[object]]) -> list[str]:
    lines = ["", title]
    if not rows:
        return [*lines, "  nema"]
    cells = [list(header), *([str(value) for value in row] for row in rows)]
    widths = [max(len(row[i]) for row in cells) for i in range(len(header))]
    return lines + [
        "  " + "  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)).rstrip()
        for row in cells
    ]


def as_text(report: dict[str, Any]) -> str:
    shared = report["shared_accommodations"]
    unpriced = report["unpriced_offers"]
    lines = [
        f"Pokrivenost na dan {report['day']} (baza: {report['database']})",
        f"Važećih ponuda: {report['offers']}, agencija: {report['agencies']}, "
        f"smeštaja: {report['accommodations']}",
        *_table(
            "Važeće ponude po agenciji, mestu i mesecu polaska",
            ("agencija", "mesto", "mesec", "ponuda"),
            [
                [r["agency"], r["destination"] or "(bez mesta)", r["month"], r["offers"]]
                for r in report["offers_by_month"]
            ],
        ),
        *_table(
            f"Smeštaji kod dve ili više agencija: {len(shared)}",
            ("smeštaj", "mesto", "ponuda", "agencije"),
            [
                [
                    r["name"],
                    r["destination"] or "(bez mesta)",
                    r["offers"],
                    ", ".join(r["agencies"]),
                ]
                for r in shared
            ],
        ),
        *_table(
            f"Važeće ponude bez ijedne cene: {len(unpriced)}",
            ("agencija", "ponuda", "adresa"),
            [[r["agency"], r["title"], r["url"]] for r in unpriced],
        ),
        *_table(
            "Klikovi ka agencijama po mesecu",
            ("mesec", "agencija", "klikova"),
            [[r["month"], r["agency"], r["clicks"]] for r in report["clicks"]],
        ),
        *_table(
            f"Najčešće pretrage bez rezultata (najviše {_TOP_MISSES})",
            ("mesto", "pretraga", "poslednji dan"),
            [
                [r["destination"], r["searches"], r["last_day"]]
                for r in report["searches_without_result"]
            ],
        ),
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m travelapi.coverage")
    parser.add_argument("--json", action="store_true", help="isti podaci kao JSON")
    as_json: bool = parser.parse_args(argv).json
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # preusmeren ispis na Windows-u nije UTF-8
    report = read(today_in_belgrade())
    print(
        json.dumps(report, ensure_ascii=False, indent=2, default=str)
        if as_json
        else as_text(report)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
