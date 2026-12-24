"""`GET /api/destinations`: predlozi destinacija za formu pretrage, nad geo seed-om."""

from __future__ import annotations

import os
from datetime import date
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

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
            "similar": False,
            "activeOffers": 0,
        }
    ]
    greece = _find(client, "grčka")[0]
    assert (greece["kind"], greece["parent"]) == ("COUNTRY", None)


@pytest.mark.parametrize("q", ["Čačak", "cacak", "ČAČ", "чачак", "  čačak "])
def test_pismo_i_kvacice_nisu_bitni(client: TestClient, q: str) -> None:
    assert "cacak" in _slugs(client, q)


def test_trazi_po_pocetku_bilo_koje_reci(client: TestClient) -> None:
    assert "neos-marmaras" in _slugs(client, "marma")
    assert "neos-marmaras" not in _slugs(client, "armaras")


def test_tacno_ime_je_prvo(client: TestClient) -> None:
    assert _slugs(client, "bar")[0] == "bar"


@pytest.mark.parametrize(
    ("q", "slug"),
    [
        ("Chalkidiki", "halkidiki"),
        ("chalk", "halkidiki"),
        ("Corfu", "krf"),
        ("Thassos", "tasos"),
        ("del sol", "kosta-del-sol"),
        ("arabian", None),
        ("emirates", "ujedinjeni-arapski-emirati"),
    ],
)
def test_strano_ime_iz_potvrdjenog_aliasa(client: TestClient, q: str, slug: str | None) -> None:
    exact = [d["slug"] for d in _find(client, q) if not d["similar"]]
    assert exact[:1] == ([slug] if slug else [])


def test_mesto_sa_vise_imena_izlazi_jednom(client: TestClient) -> None:
    slugs = _slugs(client, "ser") + _slugs(client, "kre")
    assert {"srbija", "krit"} <= set(slugs)
    for q in ("ser", "kre", "gr", "sar"):
        found = _slugs(client, q)
        assert len(found) == len(set(found))


@pytest.mark.parametrize(
    ("q", "slug"),
    [
        ("halkidki", "halkidiki"),
        ("hanoti", "hanioti"),
        ("neos marmras", "neos-marmaras"),
        ("krff", "krf"),
        ("antalja", "antalija"),
        ("tursk", "turska"),
        ("sitnija", "sitonija"),
        ("zlatbor", "zlatibor"),
    ],
)
def test_pogresno_otkucano_nudi_pravo_mesto(client: TestClient, q: str, slug: str) -> None:
    """Osam proba iz `docs/design/funkcije-v1.md`, odeljak 3."""
    first = _find(client, q)[0]
    assert first["slug"] == slug
    assert first["similar"] is (q != "tursk")  # "tursk" je početak imena, ne greška


def test_greska_u_stranom_imenu(client: TestClient) -> None:
    first = _find(client, "chalkidki")[0]
    assert (first["slug"], first["similar"]) == ("halkidiki", True)


@pytest.mark.parametrize(
    ("q", "found", "similar"),
    [
        ("kost", {"kosta-brava", "kosta-del-sol", "kosta-dorada"}, "kos"),
        ("barc", {"barselona"}, "bar"),
        ("banja luka", {"banja-luka"}, "lukovska-banja"),
    ],
)
def test_tacno_i_pocetak_reci_su_ispred_slicnih(
    client: TestClient, q: str, found: set[str], similar: str
) -> None:
    data = _find(client, q)
    assert {d["slug"] for d in data if not d["similar"]} == found
    assert similar in {d["slug"] for d in data if d["similar"]}
    flags = [d["similar"] for d in data]
    assert flags == sorted(flags)


@pytest.mark.parametrize("q", ["pariz na moru", "xyzabc"])
def test_ispod_praga_se_ne_nudi(client: TestClient, q: str) -> None:
    assert _find(client, q) == []


def test_nepotvrdjen_i_tudj_alias_se_ne_gledaju(client: TestClient) -> None:
    """Ime potvrđeno za jednu agenciju ne mora nikome drugom da znači isto mesto."""
    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute(
            """
            INSERT INTO destination_alias (destination_id, source_id, raw_name, normalized, status)
            SELECT d.id, x.source_id, x.name, x.name, x.status
            FROM destination d, (VALUES
                ('qqwwtudje', (SELECT min(id) FROM source), 'CONFIRMED'),
                ('qqwwceka', NULL, 'PENDING'),
                ('qqwwodbijeno', NULL, 'REJECTED')) x (name, source_id, status)
            WHERE d.slug = 'hanioti'
            """
        )
    for q in ("qqww", "qqwwtudje", "qqwwceka", "qqwwodbijeno"):
        assert _find(client, q) == []


def test_predlog_se_ne_prevodi_a_podesavanje_ne_ostaje_na_vezi() -> None:
    """Prevođenje upita (JIT) je pet puta duže od njega samog, a predlog se traži na svako slovo."""
    from travelapi.geo.suggest import suggest

    with psycopg.connect(DATABASE_URL or "", row_factory=dict_row) as conn:
        before = conn.execute("SHOW jit").fetchone()
        suggest(conn, "ha", date(2097, 1, 1))
        assert conn.execute("SHOW jit").fetchone() == {"jit": "off"}
        conn.commit()
        assert conn.execute("SHOW jit").fetchone() == before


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
    from travelapi import db
    from travelapi.geo.suggest import suggest

    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL) as conn:
        slugs = [r[0] for r in conn.execute("SELECT slug FROM destination WHERE is_active")]
    assert slugs
    with db.public_transaction() as conn:
        found = {s: {d.slug for d in suggest(conn, s, date(2026, 1, 1))} for s in slugs}
    missing = [s for s in slugs if s not in found[s]]
    assert missing == []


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
