"""Uklanjanje agencije na njen zahtev (H6, `docs/design/funkcije-v1.md`).

    cd apps/api && python -m travelapi.removal <source_slug>

Isključuje izvor i upisuje verdikt uslova `DENY` sa današnjim datumom. Ponude izvora odmah
nestaju iz pretrage, detalja i poređenja, a keš API-ja se menja sa spiskom uključenih izvora.
Da se izvor greškom ne uključi ponovo, uključivanje odbija sama baza
(`ck_source_enabled_requires_permission`): ponovo se uključuje samo novim, svesnim verdiktom.
Pokreće vlasnik baze, jer API ne sme da menja dozvolu izvora.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable

from . import db
from .response_cache import data_changed

_SOURCE = """
    SELECT s.id, s.slug, s.is_enabled, s.tos_verdict, s.tos_checked_at, a.name AS agency
    FROM source s JOIN agency a ON a.id = s.agency_id
    WHERE s.slug = %(slug)s
"""

_REMOVE = """
    UPDATE source
    SET is_enabled = FALSE, tos_verdict = 'DENY', tos_checked_at = now(), updated_at = now()
    WHERE id = %(id)s
    RETURNING tos_checked_at
"""


def main(argv: list[str] | None = None, ask: Callable[[str], str] = input) -> int:
    parser = argparse.ArgumentParser(prog="python -m travelapi.removal")
    parser.add_argument("source_slug", help="izvor koji se uklanja, npr. soleazur-grcka")
    slug: str = parser.parse_args(argv).source_slug

    with db.transaction() as conn:
        print(f"Baza: {conn.info.dbname} na {conn.info.host}:{conn.info.port}")
        source = conn.execute(_SOURCE, {"slug": slug}).fetchone()
        if source is None:
            print(f"Nema izvora {slug!r}. Nista nije promenjeno.")
            return 1
        print(
            f"Izvor {source['slug']} ({source['agency']}): ukljucen={source['is_enabled']}, "
            f"uslovi={source['tos_verdict']} od {source['tos_checked_at']}"
        )
        if ask("Ukloniti izvor i upisati DENY? Upisi DA: ").strip() != "DA":
            print("Nista nije promenjeno.")
            return 1
        removed = conn.execute(_REMOVE, {"id": source["id"]}).fetchone()
        if removed is None:
            raise RuntimeError(f"izvor {slug} je nestao tokom uklanjanja")
        data_changed(conn)
    print(f"Uklonjeno: {slug} iskljucen, uslovi DENY od {removed['tos_checked_at']}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
