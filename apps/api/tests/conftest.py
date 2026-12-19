"""Testovi koji idu kroz HTTP upisuju ponude, pa rade samo nad test bazom.

Izvori su uključeni migracijom V7, sa stvarnim verdiktima, pa ih testovi više ne uključuju.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import psycopg
import pytest

_TEST_DB_NAME = "kudaputujem_test"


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
