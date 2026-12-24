"""Testovi koji idu kroz HTTP upisuju ponude, pa rade samo nad test bazom.

Izvori su uključeni migracijom V7, sa stvarnim verdiktima, pa ih testovi više ne uključuju.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import sql

_TEST_DB_NAME = "kudaputujem_test"

# Tabele u koje upisuju ingest i runde. Redosled je redosled brisanja; `departure`,
# `price_option` i ostalo ispod ponude briše baza (ON DELETE CASCADE).
_WRITTEN_BY_INGEST = ("offer", "accommodation", "destination_alias", "crawl_run")
_MUST_NOT_GROW = (*_WRITTEN_BY_INGEST, "departure", "price_option", "price_history",
                  "surcharge_history", "source", "agency")


def _test_database() -> str | None:
    """Adresa baze ako je to test baza. Ni u jednoj drugoj se ništa ne briše."""
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        return None
    name = psycopg.conninfo.conninfo_to_dict(database_url).get("dbname")
    return database_url if name == _TEST_DB_NAME else None


def _per_table(database_url: str, expression: str, tables: tuple[str, ...]) -> dict[str, int]:
    with psycopg.connect(database_url) as conn:
        result = {}
        for table in tables:
            row = conn.execute(
                sql.SQL("SELECT {} FROM {}").format(sql.SQL(expression), sql.Identifier(table))
            ).fetchone()
            assert row is not None
            result[table] = row[0]
        return result


@pytest.fixture(scope="session", autouse=True)
def tests_leave_no_rows() -> Iterator[None]:
    """Kapija: posle svih testova u bazi je isti broj redova kao pre njih."""
    database_url = _test_database()
    if database_url is None:
        yield
        return
    before = _per_table(database_url, "count(*)", _MUST_NOT_GROW)
    yield
    after = _per_table(database_url, "count(*)", _MUST_NOT_GROW)
    left = {table: after[table] - before[table] for table in before if after[table] > before[table]}
    assert not left, f"testovi su ostavili redove u bazi: {left}"


def _as_user(database_url: str, user: str) -> str:
    return psycopg.conninfo.make_conninfo(database_url, user=user, password=user)


@pytest.fixture(autouse=True)
def database_user(request: pytest.FixtureRequest) -> Iterator[None]:
    """API u testovima radi pod svojim korisnicima, javnim i za upis (`/internal`), pa pravo koje
    fali obara test. Modul sa `pytestmark = pytest.mark.database_owner` proverava ono što se
    pokreće pod vlasnikom, a sa `database_ingest` kod koji zove samo `/internal` (upis ponuda,
    provera kruga), pa i bez `db.ingest_role()` radi pod korisnikom upisa."""
    from travelapi import db
    from travelapi.config import settings

    database_url = _test_database()
    if database_url is None:
        yield
        return
    is_owner = request.node.get_closest_marker("database_owner") is not None
    is_ingest = request.node.get_closest_marker("database_ingest") is not None
    ingest = database_url if is_owner else _as_user(database_url, "kudaputujem_ingest")
    public = _as_user(database_url, "kudaputujem_api")
    wanted = database_url if is_owner else ingest if is_ingest else public
    if (settings.database_url, settings.ingest_database_url) != (wanted, ingest):
        db.close_pool()
        settings.database_url = wanted
        settings.ingest_database_url = ingest
    yield


@pytest.fixture(autouse=True)
def remove_written_rows(request: pytest.FixtureRequest) -> Iterator[None]:
    """Briše sve što je test upisao kroz ingest, i kad test padne.

    Ingest potvrđuje transakciju po ponudi, pa ne može sve da se poništi odjednom. Važi za
    module koji čitaju `DATABASE_URL`, jer samo oni rade sa bazom. Novi redovi se
    prepoznaju po `id` većem od najvećeg pre testa; ono što je već bilo u bazi ostaje.
    """
    database_url = _test_database()
    if database_url is None or not hasattr(request.module, "DATABASE_URL"):
        yield
        return
    before = _per_table(database_url, "COALESCE(max(id), 0)", _WRITTEN_BY_INGEST)
    yield
    with psycopg.connect(database_url) as conn:
        for table, last_id in before.items():
            conn.execute(
                sql.SQL("DELETE FROM {} WHERE id > %s").format(sql.Identifier(table)), (last_id,)
            )


@pytest.fixture(autouse=True)
def only_test_database(request: pytest.FixtureRequest) -> None:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url or "client" not in request.fixturenames:
        return
    if psycopg.conninfo.conninfo_to_dict(database_url).get("dbname") != _TEST_DB_NAME:
        pytest.skip(f"upisuje ponude, radi samo u bazi {_TEST_DB_NAME}")


@pytest.fixture(autouse=True)
def fresh_rate_limit() -> Iterator[None]:
    """Svi testovi dolaze sa iste adrese, pa bi bez ovoga zajedno potrošili ograničenje."""
    from travelapi.rate_limit import limiter

    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture(autouse=True)
def fresh_clicks() -> Iterator[None]:
    """Svi testovi dolaze sa iste adrese, a ista adresa se broji jednom dnevno."""
    from travelapi.click.seen import seen
    from travelapi.search.misses import searched

    seen.reset()
    searched.reset()
    yield
    seen.reset()
    searched.reset()


@pytest.fixture(autouse=True)
def without_response_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    """Testovi menjaju bazu i odmah ponavljaju isti upit. Keš proverava test_response_cache.py."""
    from travelapi.config import settings

    monkeypatch.setattr(settings, "response_cache_seconds", 0)
