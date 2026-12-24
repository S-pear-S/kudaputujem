"""Javni i interni deo API-ja rade pod razlicitim korisnicima baze (bezbednost-v2 B1, ZADATAK 116).

Rupa u javnom delu (npr. SQL injekcija) ne sme da ima pravo da menja ponude, termine, cene i kurs.
Upis radi samo `/internal`, pod korisnikom `kudaputujem_ingest`.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql

DATABASE_URL = os.environ.get("DATABASE_URL")

pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

#: Jedini upis javnog dela: ono sto stvara posetilac.
_PUBLIC_WRITES = {
    ("offer_click", "INSERT"),
    ("search_miss", "INSERT"),
    ("search_miss", "UPDATE"),
}

#: Upis ponuda, krugova i stanja izvora. Nova tabela ili novo pravo mora ovde svesno da se doda,
#: uz mesto u kodu /internal koje ga koristi (spisak je u REZULTATU 119 i u bezbednost-v2.md, B1).
_INGEST_WRITES = {
    ("accommodation", "INSERT"),
    ("accommodation", "UPDATE"),
    ("accommodation_alias", "INSERT"),
    ("accommodation_proposal", "INSERT"),
    ("crawl_run", "INSERT"),
    ("crawl_run", "UPDATE"),
    ("data_version", "UPDATE"),
    ("departure", "INSERT"),
    ("departure", "UPDATE"),
    ("departure_price_index", "DELETE"),
    ("departure_price_index", "INSERT"),
    ("destination_alias", "INSERT"),
    ("offer", "INSERT"),
    ("offer", "UPDATE"),
    ("price_history", "INSERT"),
    ("price_history", "UPDATE"),
    ("price_option", "DELETE"),
    ("price_option", "INSERT"),
    ("source", "UPDATE"),
    ("surcharge", "DELETE"),
    ("surcharge", "INSERT"),
    ("surcharge_history", "INSERT"),
    ("surcharge_history", "UPDATE"),
    ("transport_leg", "DELETE"),
    ("transport_leg", "INSERT"),
}

# Svaka tabela, pogled i niz u semi, i svako pravo kojim se nesto menja. Pravo nad bar jednom
# kolonom se racuna (UPDATE nad `source` i `price_history` je po kolonama).
_WRITES = """
SELECT c.relname AS name, p.privilege
FROM pg_class c
CROSS JOIN (VALUES ('INSERT'), ('UPDATE'), ('DELETE'), ('TRUNCATE'), ('TRIGGER'), ('REFERENCES'))
    AS p(privilege)
WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
  AND (has_table_privilege(%(role)s, c.oid, p.privilege)
       OR (p.privilege IN ('INSERT', 'UPDATE', 'REFERENCES')
           AND has_any_column_privilege(%(role)s, c.oid, p.privilege)))
UNION ALL
SELECT c.relname, 'UPDATE'
FROM pg_class c
WHERE c.relnamespace = 'public'::regnamespace
  -- CASE, jer AND ne cuva redosled, a funkcija pada nad tabelom
  AND CASE WHEN c.relkind = 'S' THEN has_sequence_privilege(%(role)s, c.oid, 'UPDATE') END
"""


def _writes(role: str) -> set[tuple[str, str]]:
    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL) as conn:
        rows = conn.execute(_WRITES, {"role": role}).fetchall()
    return {(name, privilege) for name, privilege in rows}


def test_javni_deo_pise_samo_klik_i_pretragu_bez_rezultata() -> None:
    assert _writes("kudaputujem_api") == _PUBLIC_WRITES


def test_korisnik_upisa_pise_samo_ponude_krugove_i_stanje_izvora() -> None:
    assert _writes("kudaputujem_ingest") == _INGEST_WRITES


def _statement(table: str, privilege: str) -> sql.Composed:
    """Naredba koja trazi samo to pravo i nista ne menja: baza proverava pravo pre prvog reda."""
    target = sql.Identifier(table)
    if privilege == "INSERT":
        return sql.SQL("INSERT INTO {} DEFAULT VALUES").format(target)
    if privilege == "DELETE":
        return sql.SQL("DELETE FROM {} WHERE false").format(target)
    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL) as conn:  # kolona koju korisnik upisa sme da menja
        row = conn.execute(
            """
            SELECT column_name FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %(table)s
              AND has_column_privilege('kudaputujem_ingest', %(table)s, column_name, 'UPDATE')
            ORDER BY ordinal_position LIMIT 1
            """,
            {"table": table},
        ).fetchone()
    assert row is not None, table
    column = sql.Identifier(row[0])
    return sql.SQL("UPDATE {} SET {} = {} WHERE false").format(target, column, column)


@pytest.mark.parametrize(("table", "privilege"), sorted(_INGEST_WRITES))
def test_javni_deo_dobija_odbijanje(table: str, privilege: str) -> None:
    """Svako pravo oduzeto javnom delu (REVOKE u V29), probano pravom naredbom."""
    from travelapi import db

    statement = _statement(table, privilege)
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        db.transaction() as conn,
    ):
        assert conn.execute("SELECT current_user AS who").fetchone() == {"who": "kudaputujem_api"}
        conn.execute(statement)
        conn.rollback()  # kad pravo ipak postoji, baza ostaje cela


#: Prava koja /internal ne koristi, oduzeta u V30 (ZADATAK 119): ove tabele menjaju samo skripte
#: koje pokrece vlasnik baze (review, `apply_latest_rates`). Upis aliasa i predloga je
#: `ON CONFLICT DO NOTHING`, za koji je dovoljan INSERT.
_INGEST_REVOKED = {
    ("accommodation_alias", "UPDATE"),
    ("accommodation_proposal", "UPDATE"),
    ("departure_price_index", "UPDATE"),
    ("destination_alias", "UPDATE"),
}


@pytest.mark.parametrize(("table", "privilege"), sorted(_INGEST_REVOKED))
def test_korisnik_upisa_ne_menja_ono_sto_menja_samo_vlasnik(table: str, privilege: str) -> None:
    from travelapi import db

    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL) as conn:
        row = conn.execute(
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_schema = 'public' AND table_name = %(table)s"
            " ORDER BY ordinal_position LIMIT 1",
            {"table": table},
        ).fetchone()
    assert row is not None, table
    target, column = sql.Identifier(table), sql.Identifier(row[0])
    statements = [
        sql.SQL("UPDATE {} SET {} = {} WHERE false").format(target, column, column),
        sql.SQL("SELECT 1 FROM {} WHERE false FOR UPDATE").format(target),
    ]
    for statement in statements:
        with (
            pytest.raises(psycopg.errors.InsufficientPrivilege),
            db.ingest_role(),
            db.transaction() as conn,
        ):
            who = conn.execute("SELECT current_user AS who").fetchone()
            assert who == {"who": "kudaputujem_ingest"}
            conn.execute(statement)
            conn.rollback()  # kad pravo ipak postoji, baza ostaje cela


def test_interne_rute_rade_pod_korisnikom_upisa() -> None:
    from travelapi import db

    with db.transaction() as conn:
        public = conn.execute("SELECT current_user AS who").fetchone()
    with db.ingest_role(), db.transaction() as conn:
        internal = conn.execute("SELECT current_user AS who").fetchone()

    assert public is not None and public["who"] == "kudaputujem_api"
    assert internal is not None and internal["who"] == "kudaputujem_ingest"


class _SpyPool:
    """Pool koji za svaku pozajmljenu vezu zapamti pod kojim korisnikom radi."""

    def __init__(self, pool: Any, seen: list[str]) -> None:
        self._pool, self._seen = pool, seen

    @contextmanager
    def connection(self, *args: Any, **kwargs: Any) -> Iterator[Any]:
        with self._pool.connection(*args, **kwargs) as conn:
            row = conn.execute("SELECT current_user AS who").fetchone()
            self._seen.append(row["who"])
            yield conn


def test_http_interne_rute_pod_korisnikom_upisa_javne_pod_javnim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pravi zahtevi, naizmenicno: veza korisnika upisa nikad ne sluzi javnoj ruti, ni obrnuto."""
    from travelapi import db
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.response_cache import cache

    seen: list[str] = []
    real = db.get_pool
    monkeypatch.setattr(db, "get_pool", lambda: _SpyPool(real(), seen))
    client = TestClient(app)
    headers = {"X-Api-Key": settings.ingest_api_key}

    def users(method: str, path: str, **kwargs: Any) -> tuple[set[str], Any]:
        seen.clear()
        cache.clear()  # javni odgovor iz kesa ne bi isao u bazu
        response = client.request(method, path, **kwargs)
        assert response.status_code == 200, response.text
        assert seen, path
        return set(seen), response

    run_id = None
    try:
        who, response = users(
            "POST", "/internal/runs", json={"source_slug": "soleazur-grcka"}, headers=headers
        )
        run_id = response.json()["run_id"]  # upis u crawl_run je uspeo
        assert who == {"kudaputujem_ingest"}
        assert users("GET", "/api/destinations", params={"q": "hanioti"})[0] == {"kudaputujem_api"}
        assert users("GET", "/internal/sources", headers=headers)[0] == {"kudaputujem_ingest"}
        assert users("GET", "/api/destinations", params={"q": "hanioti"})[0] == {"kudaputujem_api"}
    finally:
        if run_id is not None:
            assert DATABASE_URL is not None
            with psycopg.connect(DATABASE_URL) as conn:
                conn.execute("DELETE FROM crawl_run WHERE id = %(id)s", {"id": run_id})
