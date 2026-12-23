"""API radi pod korisnikom koji ne može da menja šemu (docs/design/bezbednost-v1.md, 5, stavka 1).

Da su mu data prava dovoljna, proverava ceo skup testova: API u njima radi pod istim korisnikom.
"""

from __future__ import annotations

import os
from typing import Any, LiteralString

import psycopg
import pytest

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")


@pytest.mark.parametrize(
    "query",
    [
        "CREATE TABLE proba (id INT)",
        "CREATE TEMP TABLE proba (id INT)",
        "CREATE SCHEMA proba",
        "CREATE FUNCTION proba() RETURNS INT LANGUAGE sql AS 'SELECT 1'",
        "CREATE ROLE proba",
        "CREATE INDEX proba ON offer (id)",
        "ALTER TABLE offer ADD COLUMN proba INT",
        "ALTER TABLE offer DISABLE TRIGGER ALL",
        "DROP TABLE offer CASCADE",
        "TRUNCATE offer CASCADE",
        "DELETE FROM offer",
        "DELETE FROM agency",
        "UPDATE source SET is_enabled = TRUE",
        "UPDATE source SET tos_verdict = 'ALLOW'",
        "INSERT INTO agency (slug, name) VALUES ('proba', 'Proba')",
        "UPDATE alembic_version SET version_num = '0001'",
        "SELECT * FROM lead",
        "SET ROLE kudaputujem_test",
    ],
)
def test_korisnik_api_ja_nema_pravo(query: LiteralString) -> None:
    from travelapi import db

    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        db.transaction() as conn,
    ):
        conn.execute(query)
        conn.rollback()  # kad pravo ipak postoji, baza ostaje cela


def _public(monkeypatch: pytest.MonkeyPatch) -> Any:
    from travelapi.config import settings

    monkeypatch.setattr(settings, "cors_allowed_origins", ["https://primer.rs"])
    monkeypatch.setattr(settings, "ingest_api_key", "a" * 32)
    monkeypatch.setattr(settings, "admin_api_key", "b" * 32)
    monkeypatch.setattr(settings, "warm_up_cache", False)
    from travelapi.app import create_app

    return create_app()


@pytest.mark.database_owner
def test_javni_api_se_ne_pokrece_pod_vlasnikom(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    with (
        pytest.raises(RuntimeError, match="kudaputujem_api"),
        TestClient(_public(monkeypatch)),
    ):
        pass


def test_javni_api_se_pokrece_pod_svojim_korisnikom(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    with TestClient(_public(monkeypatch)) as client:
        assert client.get("/api/sitemap").status_code == 200


@pytest.mark.parametrize(
    "query",
    [
        "CREATE TABLE proba (id INT)",
        "DROP TABLE offer CASCADE",
        "TRUNCATE offer CASCADE",
        "DELETE FROM offer",
        "DELETE FROM agency",
        "UPDATE source SET is_enabled = TRUE",
        "UPDATE source SET tos_verdict = 'ALLOW'",
        "INSERT INTO agency (slug, name) VALUES ('proba', 'Proba')",
        "UPDATE alembic_version SET version_num = '0001'",
        "SET ROLE kudaputujem_test",
    ],
)
def test_korisnik_upisa_nema_pravo(query: LiteralString) -> None:
    """Ni korisnik za `/internal` (bezbednost-v2 B1) ne menja šemu, dozvole izvora ni agencije."""
    from travelapi import db

    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        db.ingest_role(),
        db.transaction() as conn,
    ):
        conn.execute(query)
        conn.rollback()


@pytest.mark.parametrize("ingest", ["", "isti"])
def test_javni_api_trazi_posebnog_korisnika_upisa(
    monkeypatch: pytest.MonkeyPatch, ingest: str
) -> None:
    from fastapi.testclient import TestClient

    from travelapi.config import settings

    app = _public(monkeypatch)
    url = settings.database_url if ingest == "isti" else ""
    monkeypatch.setattr(settings, "ingest_database_url", url)
    with (
        pytest.raises(RuntimeError, match="INGEST_DATABASE_URL"),
        TestClient(app),
    ):
        pass
