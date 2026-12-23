"""Javni i interni deo API-ja rade pod razlicitim korisnicima baze (bezbednost-v2 B1, ZADATAK 116).

Rupa u javnom delu (npr. SQL injekcija) ne sme da ima pravo da menja ponude, termine, cene i kurs.
Upis radi samo `/internal`, pod korisnikom `kudaputujem_ingest`.
"""

from __future__ import annotations

import os

import psycopg
import pytest

DATABASE_URL = os.environ.get("DATABASE_URL")

pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

#: Tabele koje menja samo upis ponuda i kursa, i prava koja javni deo vise nema.
_WRITTEN_BY_INGEST = [
    ("offer", "INSERT"),
    ("offer", "UPDATE"),
    ("departure", "INSERT"),
    ("departure", "UPDATE"),
    ("price_option", "INSERT"),
    ("price_option", "DELETE"),
    ("exchange_rate", "INSERT"),
    ("exchange_rate", "UPDATE"),
    ("departure_price_index", "INSERT"),
    ("crawl_run", "INSERT"),
    ("price_history", "INSERT"),
    ("data_version", "UPDATE"),
    ("source", "UPDATE"),
]


def _privileges(role: str, checks: list[tuple[str, str]]) -> dict[tuple[str, str], bool]:
    """Pravo nad celom tabelom ili nad bar jednom kolonom (UPDATE nad `source` je po kolonama)."""
    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL) as conn:
        found = {}
        for table, privilege in checks:
            query = (
                "SELECT has_table_privilege(%(role)s, %(table)s, %(privilege)s)"
                if privilege == "DELETE"  # nema ga nad kolonom
                else "SELECT has_any_column_privilege(%(role)s, %(table)s, %(privilege)s)"
            )
            row = conn.execute(
                query, {"role": role, "table": table, "privilege": privilege}
            ).fetchone()
            found[(table, privilege)] = bool(row and row[0])
        return found


def test_javni_deo_ne_moze_da_pise_ponude_ni_cene() -> None:
    allowed = _privileges("kudaputujem_api", _WRITTEN_BY_INGEST)
    assert [check for check, granted in allowed.items() if granted] == []


def test_interni_deo_moze_da_pise_ponude_i_cene() -> None:
    allowed = _privileges("kudaputujem_ingest", _WRITTEN_BY_INGEST)
    assert [check for check, granted in allowed.items() if not granted] == []


def test_javni_deo_i_dalje_belezi_klik_i_pretragu_bez_rezultata() -> None:
    allowed = _privileges(
        "kudaputujem_api",
        [("offer_click", "INSERT"), ("search_miss", "INSERT"), ("search_miss", "UPDATE")],
    )
    assert all(allowed.values()), allowed


def test_interne_rute_rade_pod_korisnikom_upisa() -> None:
    from travelapi import db

    with db.transaction() as conn:
        public = conn.execute("SELECT current_user AS who").fetchone()
    with db.ingest_role(), db.transaction() as conn:
        internal = conn.execute("SELECT current_user AS who").fetchone()

    assert public is not None and public["who"] == "kudaputujem_api"
    assert internal is not None and internal["who"] == "kudaputujem_ingest"
