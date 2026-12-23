"""Test baza za pun `pytest` bez `.env`.

Ako `DATABASE_URL` nije postavljen a `postgres-test` iz `docker-compose.yml` radi na
portu 5433, testovi koriste njega, sa migracijama primenjenim jednom po sesiji. Ako ne
radi, ništa se ne postavlja i testovi sa bazom ostaju preskočeni. Spolja postavljen
`DATABASE_URL` se ne dira.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

TEST_DATABASE_URL = (
    "postgresql://kudaputujem_test:kudaputujem_test@localhost:5433/kudaputujem_test"
)
# Pod ovim korisnicima u testovima radi API, kao na javnom sajtu (docker/api-user.sql): javni deo
# i rute /internal.
API_DATABASE_URLS = (
    "postgresql://kudaputujem_api:kudaputujem_api@localhost:5433/kudaputujem_test",
    "postgresql://kudaputujem_ingest:kudaputujem_ingest@localhost:5433/kudaputujem_test",
)
# Greške iz testova se ne šalju ni kad je DSN u `.env`.
os.environ["SENTRY_DSN"] = ""
API_DIR = Path(__file__).resolve().parent / "apps" / "api"


def _test_db_available() -> bool:
    try:
        with psycopg.connect(TEST_DATABASE_URL, connect_timeout=2):
            return True
    except psycopg.OperationalError:
        return False


def pytest_configure(config: pytest.Config) -> None:
    """Mora pre kolekcije: test moduli čitaju `DATABASE_URL` pri importu."""
    if "DATABASE_URL" in os.environ or not _test_db_available():
        return

    env = {**os.environ, "DATABASE_URL": TEST_DATABASE_URL}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=API_DIR,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        # Baza radi a migracije ne prolaze: to je kvar, ne razlog za tiho preskakanje.
        raise pytest.UsageError(
            f"alembic upgrade head nad test bazom nije uspeo:\n{result.stdout}{result.stderr}"
        )
    for url in API_DATABASE_URLS:
        try:
            psycopg.connect(url, connect_timeout=2).close()
        except psycopg.OperationalError as exc:
            user = psycopg.conninfo.conninfo_to_dict(url)["user"]
            raise pytest.UsageError(
                f"Test baza je starija od korisnika {user}. Napraviti je ponovo: "
                "docker compose --profile test up -d --force-recreate --wait postgres-test"
            ) from exc
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL
