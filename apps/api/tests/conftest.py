"""Uključeni izvori za testove koji otvaraju rundu kroz HTTP.

Posle V5 su svi izvori ugašeni dok im se ne provere uslovi, pa `POST /internal/runs`
vraća 400. Ovde se u TEST bazu upisuje izmišljena dozvola, i posle testa briše.

Izmišljen verdikt ne sme da završi u razvojnoj bazi: tamo bi izgledao kao stvarna
provera. Zato se testovi koji ga traže preskaču na svakoj bazi osim `kudaputujem_test`.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import psycopg
import pytest

_TEST_DB_NAME = "kudaputujem_test"
_SLUGS = ["soleazur-grcka", "oktopod-grcka"]


@pytest.fixture(autouse=True)
def enabled_sources(request: pytest.FixtureRequest) -> Iterator[None]:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url or "client" not in request.fixturenames:
        yield
        return

    with psycopg.connect(database_url, autocommit=True) as conn:
        if conn.info.dbname != _TEST_DB_NAME:
            pytest.skip(f"traži uključen izvor, a to se podešava samo u bazi {_TEST_DB_NAME}")
        conn.execute(
            """
            UPDATE source SET
                robots_verdict = 'ALLOW_NO_ROBOTS', robots_checked_at = now(),
                tos_verdict = 'ALLOW', tos_checked_at = now(), is_enabled = TRUE
            WHERE slug = ANY(%(slugs)s)
            """,
            {"slugs": _SLUGS},
        )
        try:
            yield
        finally:
            conn.execute(
                """
                UPDATE source SET
                    robots_verdict = 'UNKNOWN', robots_checked_at = NULL,
                    tos_verdict = 'UNKNOWN', tos_checked_at = NULL, is_enabled = FALSE
                WHERE slug = ANY(%(slugs)s)
                """,
                {"slugs": _SLUGS},
            )
