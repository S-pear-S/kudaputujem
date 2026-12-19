"""`GET /api/destinations`: predlozi destinacija za formu pretrage, nad geo seed-om."""

from __future__ import annotations

import os
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")


@pytest.fixture
def client() -> TestClient:
    from travelapi.app import app

    return TestClient(app)


def _find(client: TestClient, q: str) -> list[dict[str, Any]]:
    response = client.get("/api/destinations", params={"q": q})
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()["data"]
    return found


def _slugs(client: TestClient, q: str) -> list[str]:
    return [d["slug"] for d in _find(client, q)]


def test_oblik_odgovora(client: TestClient) -> None:
    assert _find(client, "neos mar") == [
        {
            "nameSr": "Neos Marmaras",
            "slug": "neos-marmaras",
            "kind": "RESORT",
            "parent": {"nameSr": "Sitonija", "slug": "sitonija"},
        }
    ]
    (greece,) = _find(client, "grčka")
    assert (greece["kind"], greece["parent"]) == ("COUNTRY", None)


@pytest.mark.parametrize("q", ["Čačak", "cacak", "ČAČ", "чачак", "  čačak "])
def test_pismo_i_kvacice_nisu_bitni(client: TestClient, q: str) -> None:
    assert "cacak" in _slugs(client, q)


def test_trazi_po_pocetku_bilo_koje_reci(client: TestClient) -> None:
    assert "neos-marmaras" in _slugs(client, "marma")
    assert "neos-marmaras" not in _slugs(client, "armaras")


def test_tacno_ime_je_prvo(client: TestClient) -> None:
    assert _slugs(client, "bar")[0] == "bar"


def test_najvise_deset(client: TestClient) -> None:
    assert len(_find(client, "b")) == 10


@pytest.mark.parametrize("q", ["%", "_", "!!!", "nema takvog mesta"])
def test_bez_pogotka_je_prazno(client: TestClient, q: str) -> None:
    assert _find(client, q) == []


def test_neaktivna_ne_izlazi(client: TestClient) -> None:
    assert DATABASE_URL is not None
    switch = "UPDATE destination SET is_active = %s WHERE slug = 'perast'"
    assert _slugs(client, "perast") == ["perast"]
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute(switch, (False,))
        assert _slugs(client, "perast") == []
    finally:
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute(switch, (True,))


def test_svaka_se_nalazi_po_svom_slugu(client: TestClient) -> None:
    """Stranica rezultata zna samo slug iz adrese i ovako dolazi do imena."""
    from travelapi.geo.suggest import suggest

    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL) as conn:
        slugs = [r[0] for r in conn.execute("SELECT slug FROM destination WHERE is_active")]
    assert slugs
    assert [s for s in slugs if s not in {d.slug for d in suggest(s)}] == []


@pytest.mark.parametrize("params", [{}, {"q": ""}, {"q": "a" * 101}, {"q": "a", "limit": "50"}])
def test_neispravan_ulaz_je_422(client: TestClient, params: dict[str, str]) -> None:
    response = client.get("/api/destinations", params=params)
    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"


def test_vazi_isto_ogranicenje_zahteva(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Broji se zajedno sa pretragom, po istoj adresi."""
    from travelapi.config import settings

    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    monkeypatch.setattr("travelapi.rate_limit.time.monotonic", lambda: 5000.0)
    assert client.get("/api/search?adults=0").status_code == 422
    assert client.get("/api/destinations?q=bar").status_code == 200
    assert client.get("/api/destinations?q=bar").status_code == 429


def test_odgovor_sme_da_se_kesira(client: TestClient) -> None:
    response = client.get("/api/destinations?q=bar", headers={"Origin": "http://localhost:3000"})
    assert response.headers["cache-control"] == "public, max-age=60"
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "Origin" in response.headers["vary"]
