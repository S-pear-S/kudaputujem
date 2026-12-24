"""Potvrda nejasnih mesta i smeštaja u terminalu (`docs/decisions/0007-normalizacija.md`).

    cd apps/api && python -m travelapi.review          # pita jedno po jedno
    cd apps/api && python -m travelapi.review --list   # samo spisak, ništa ne menja

Prvo idu mesta, jer ponuda bez mesta ne izlazi u pretrazi po mestu, pa smeštaji. Svaka odluka
se upisuje odmah, pa prekid u sredini ne gubi ništa. Preskočeno se nudi ponovo sledeći put.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from datetime import UTC, datetime

import psycopg

from . import db
from .accommodation import review as accommodation_review
from .crawl.health import all_states
from .geo import review as place_review

#: Koliko mesta se nudi uz nepoznato ime. Sličnost ispod praga za samostalno prepoznavanje
#: (0,82) ovde je dovoljna, jer bira čovek.
_MAX_PLACES = 3

_WAITING_OFFERS = """
    SELECT count(*) FROM offer o
    WHERE o.destination_id IS NULL AND norm_text(o.destination_raw) = n.normalized
      AND (n.source_id IS NULL OR o.source_id = n.source_id)
"""

_PLACES = f"""
    SELECT n.id, n.raw_name, n.normalized, s.slug AS source, ({_WAITING_OFFERS}) AS offers
    FROM destination_alias n LEFT JOIN source s ON s.id = n.source_id
    WHERE n.status = 'PENDING'
    ORDER BY offers DESC, n.id
"""

_SIMILAR_PLACES = """
    SELECT d.id, d.name_sr, d.slug, d.country_code, p.name_sr AS parent, max(x.score) AS score
    FROM (
        SELECT id, similarity(norm_text(name_sr), %(normalized)s) AS score FROM destination
        UNION ALL
        SELECT destination_id, similarity(normalized, %(normalized)s) FROM destination_alias
        WHERE status = 'CONFIRMED'
    ) x
    JOIN destination d ON d.id = x.id
    LEFT JOIN destination p ON p.id = d.parent_id
    WHERE d.is_active AND x.score >= 0.3
    GROUP BY d.id, p.name_sr
    ORDER BY score DESC, d.popularity DESC, d.id
    LIMIT %(limit)s
"""

_PROPOSALS = """
    SELECT p.id, p.similarity, dest.name_sr AS place,
           a.name, a.kind, a.stars, x.offers, x.url, x.sources,
           c.name AS other_name, c.kind AS other_kind, c.stars AS other_stars,
           y.offers AS other_offers, y.url AS other_url, y.sources AS other_sources
    FROM accommodation_proposal p
    JOIN accommodation a ON a.id = p.accommodation_id
    JOIN accommodation c ON c.id = p.candidate_id
    LEFT JOIN destination dest ON dest.id = a.destination_id
    CROSS JOIN LATERAL (
        SELECT count(*) AS offers, min(o.url) AS url, string_agg(DISTINCT s.slug, ', ') AS sources
        FROM offer o JOIN source s ON s.id = o.source_id WHERE o.accommodation_id = a.id
    ) x
    CROSS JOIN LATERAL (
        SELECT count(*) AS offers, min(o.url) AS url, string_agg(DISTINCT s.slug, ', ') AS sources
        FROM offer o JOIN source s ON s.id = o.source_id WHERE o.accommodation_id = c.id
    ) y
    WHERE p.status = 'PENDING'
    ORDER BY x.offers + y.offers DESC, p.id
"""


def main(argv: list[str] | None = None, ask: Callable[[str], str] = input) -> None:
    parser = argparse.ArgumentParser(prog="python -m travelapi.review")
    parser.add_argument("--list", action="store_true", help="samo spisak, bez izmena")
    only_list: bool = parser.parse_args(argv).list

    with db.transaction() as conn:
        print(f"Baza: {conn.info.dbname} na {conn.info.host}:{conn.info.port}")
        places = conn.execute(_PLACES).fetchall()
        proposals = conn.execute(_PROPOSALS).fetchall()
        print(f"Na cekanju: mesta {len(places)}, parova smestaja {len(proposals)}")
        for state in all_states(datetime.now(UTC)):
            for text in state.reminders:
                print(f"Podsetnik, {state.slug}: {text}")
        if only_list:
            for place in places:
                _show_place(place, _similar_places(conn, place))
            for proposal in proposals:
                _show_proposal(proposal)
            return

    try:
        _review(_PLACES, lambda row: _review_place(row, ask))
        _review(_PROPOSALS, lambda row: _review_proposal(row, ask))
    except (EOFError, KeyboardInterrupt):
        print("\nKraj. Donete odluke su upisane.")
    else:
        print("\nNema vise nicega na cekanju, osim preskocenog.")


def _review(query: str, decide: Callable[[db.Row], None]) -> None:
    """Spisak se čita ponovo posle svake odluke, jer jedna odluka menja ostale."""
    shown: set[int] = set()
    while True:
        with db.transaction() as conn:
            rows = conn.execute(query).fetchall()
        row = next((row for row in rows if row["id"] not in shown), None)
        if row is None:
            return
        shown.add(row["id"])
        decide(row)


def _answer(ask: Callable[[str], str], question: str) -> str:
    answer = ask(question).strip().lower()
    if answer == "k":
        raise EOFError  # isto kao zatvoren ulaz
    return answer


# ------------------------------------------------------------------------- mesta


def _similar_places(conn: psycopg.Connection[db.Row], place: db.Row) -> list[db.Row]:
    return conn.execute(
        _SIMILAR_PLACES, {"normalized": place["normalized"], "limit": _MAX_PLACES}
    ).fetchall()


def _show_place(place: db.Row, similar: list[db.Row]) -> None:
    print(
        f'\nMESTO "{_clean(place["raw_name"])}" (izvor: {place["source"] or "svi"}),'
        f" ponuda na cekanju: {place['offers']}"
    )
    for number, option in enumerate(similar, start=1):
        print(f"  {number}) {_place_label(option)}  slicnost {option['score']:.2f}")
    if not similar:
        print("  nema slicnih mesta")


def _place_label(row: db.Row) -> str:
    parent = f", {_clean(row['parent'])}" if row["parent"] else ""
    return f"{_clean(row['name_sr'])}{parent} ({row['country_code']}) [{row['slug']}]"


def _review_place(place: db.Row, ask: Callable[[str], str]) -> None:
    with db.transaction() as conn:
        similar = _similar_places(conn, place)
    _show_place(place, similar)
    while True:
        answer = _answer(
            ask, "  broj ili slug mesta = potvrdi, o = odbij, Enter = preskoci, k = kraj: "
        )
        if not answer:
            return
        if answer == "o":
            with db.transaction() as conn:
                place_review.reject_place(conn, place["id"])
            print("  Odbijeno: ostaje bez mesta.")
            return
        destination_id = _chosen_place(answer, similar)
        if destination_id is None:
            print("  Nema tog broja ni sluga.")
            continue
        with db.transaction() as conn:
            fixed = place_review.confirm_place(conn, place["id"], destination_id)
        print(f"  Potvrdjeno. Ispravljeno ponuda: {fixed}")
        return


def _chosen_place(answer: str, similar: list[db.Row]) -> int | None:
    if answer.isdecimal():
        number = int(answer)
        return similar[number - 1]["id"] if 1 <= number <= len(similar) else None
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT id FROM destination WHERE slug = %(slug)s AND is_active", {"slug": answer}
        ).fetchone()
    return row["id"] if row else None


# ------------------------------------------------------------------------- smeštaji


def _show_proposal(row: db.Row) -> None:
    print(f"\nSMESTAJ u mestu {_clean(row['place'] or 'nepoznato')}, slicnost {row['similarity']}")
    for label, prefix in (("novi", ""), ("postojeci", "other_")):
        stars = row[f"{prefix}stars"]
        print(
            f"  {label + ':':<11}{_clean(row[f'{prefix}name'])}"
            f" | {row[f'{prefix}kind']}"
            f" | zvezdica: {stars if stars is not None else 'nepoznato'}"
            f" | {row[f'{prefix}sources'] or 'bez ponuda'} ({row[f'{prefix}offers']})"
        )
        if row[f"{prefix}url"]:
            print(f"             {_clean(row[f'{prefix}url'])}")
    if row["kind"] != row["other_kind"] and "OTHER" not in (row["kind"], row["other_kind"]):
        print("  PAZNJA: vrsta objekta se razlikuje")
    if None not in (row["stars"], row["other_stars"]) and row["stars"] != row["other_stars"]:
        print("  PAZNJA: zvezdice se razlikuju")


def _review_proposal(row: db.Row, ask: Callable[[str], str]) -> None:
    _show_proposal(row)
    while True:
        answer = _answer(
            ask, "  d = isti smestaj, o = razliciti (ostaje poseban), Enter = preskoci, k = kraj: "
        )
        if not answer:
            return
        if answer in ("d", "o"):
            with db.transaction() as conn:
                if answer == "d":
                    accommodation_review.confirm_same(conn, row["id"])
                else:
                    accommodation_review.reject_same(conn, row["id"])
            print("  Spojeno." if answer == "d" else "  Ostaje poseban.")
            return
        print("  Upisite d, o, k ili samo Enter.")


def _clean(text: str) -> str:
    """Ime i link su sa tuđeg sajta: kontrolni znak bi mogao da prepiše ono što piše iznad."""
    return "".join(char if char.isprintable() else "?" for char in text)


if __name__ == "__main__":
    # Windows terminal ume da nema sva slova; ime sa "?" je bolje od prekida.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        main()
    finally:
        db.close_pool()
