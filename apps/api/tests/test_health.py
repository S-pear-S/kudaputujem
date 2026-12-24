"""`GET /health`: 200 samo kad baza odgovara, bez razloga u odgovoru i uz ograničenje zahteva."""

from __future__ import annotations

import os

import psycopg
import pytest
from fastapi.testclient import TestClient

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")


@pytest.fixture
def client() -> TestClient:
    from travelapi.app import app

    return TestClient(app)


def test_radi_kad_baza_odgovara(client: TestClient) -> None:
    response = client.get("/health")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_pad_baze_je_503_bez_razloga(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_: float) -> None:
        raise psycopg.OperationalError("connection to 10.0.0.5 as kudaputujem_api failed")

    assert client.get("/health").status_code == 200  # prethodni dobar odgovor se ne pamti
    monkeypatch.setattr("travelapi.db.public_transaction", broken)
    response = client.get("/health")
    assert (response.status_code, response.json()) == (503, {"status": "baza ne odgovara"})


def test_broji_se_u_ogranicenje(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi.config import settings

    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    assert [client.get("/health").status_code for _ in range(3)] == [200, 200, 429]
