"""Rok za upit na javnim rutama (docs/design/brzina-v1.md, N2). Spor upit je `pg_sleep`."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLOW = "(SELECT 1 FROM pg_sleep(20))"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings

    monkeypatch.setattr(settings, "public_query_timeout_seconds", 0.3)
    yield TestClient(app, raise_server_exceptions=False)


def _slow_down(monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    """Svaka ruta dobija svoj upit, usporen sa `pg_sleep`."""
    if path.startswith("/api/search"):
        monkeypatch.setattr("travelapi.search.service._SHOWABLE", f"{_SLOW} = 1")
    elif path.startswith(("/api/offers", "/api/compare")):
        monkeypatch.setattr("travelapi.offer.service._OFFER", f"SELECT {_SLOW}")
    elif path.startswith("/api/destinations"):
        monkeypatch.setattr("travelapi.geo.suggest._SUGGEST", f"SELECT {_SLOW}")
    else:
        monkeypatch.setattr("travelapi.click.service._TARGET", f"SELECT {_SLOW}")


def _slow_queries() -> list[str]:
    """Upiti koji upravo spavaju, po stanju u bazi: tekst dugog upita Postgres skrati, pa se
    `pg_sleep` u njemu ne vidi."""
    from travelapi import db

    with db.transaction() as conn:
        rows = conn.execute(
            """
            SELECT query FROM pg_stat_activity
            WHERE state = 'active' AND wait_event = 'PgSleep' AND datname = current_database()
            """
        ).fetchall()
    return [row["query"] for row in rows]


@pytest.mark.parametrize(
    "path",
    ["/api/search", "/api/offers/1", "/api/compare?ids=1", "/api/destinations?q=a", "/go/1"],
)
def test_spor_upit_se_prekida_i_daje_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    from travelapi import db

    with monkeypatch.context() as slow, ThreadPoolExecutor(1) as executor:
        _slow_down(slow, path)
        started = time.monotonic()
        asked = executor.submit(client.get, path)
        while not (running := _slow_queries()):
            assert not asked.done(), "spor upit se nije ni pokrenuo"
        response = asked.result()
        assert time.monotonic() - started < 5
    # Radio je baš upit te rute, sa uslovom koji spava unutar njega.
    (query,) = running
    assert ("matching AS" in query) is path.startswith("/api/search")
    assert response.status_code == 503
    body = response.json()
    assert (body["code"], body["error"]) == (
        "timeout",
        "Odgovor se predugo čeka. Pokušajte ponovo za koji minut.",
    )
    assert "cache-control" not in response.headers

    # Upit ne nastavlja da radi u bazi, a veza je slobodna i rok ne ostaje na njoj.
    assert _slow_queries() == []
    with db.transaction() as conn:
        assert conn.execute("SHOW statement_timeout").fetchone() == {"statement_timeout": "0"}
    assert client.get("/api/search").status_code == 200


def test_kad_su_sve_veze_zauzete_ne_ceka_se_unedogled(client: TestClient) -> None:
    from travelapi import db

    pool = db.get_pool()
    held = [pool.getconn() for _ in range(pool.max_size)]
    try:
        started = time.monotonic()
        response = client.get("/api/search")
        assert time.monotonic() - started < 5
    finally:
        for conn in held:
            pool.putconn(conn)
    assert (response.status_code, response.json()["code"]) == (503, "timeout")
    assert client.get("/api/search").status_code == 200


def test_spore_pretrage_ostavljaju_veze_ostalim_stranama(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi import db
    from travelapi.config import settings

    monkeypatch.setattr(settings, "public_query_timeout_seconds", 3)
    _slow_down(monkeypatch, "/api/search")
    count = db.get_pool().max_size + 6
    with ThreadPoolExecutor(count) as executor:
        searches = [executor.submit(client.get, "/api/search") for _ in range(count)]
        time.sleep(1)  # sve pretrage su stigle do baze ili čekaju red
        started = time.monotonic()
        codes = [client.get(path).status_code for path in ("/api/destinations?q=ha", "/go/1")]
        elapsed = time.monotonic() - started
        assert not any(search.done() for search in searches)
        assert {search.result().status_code for search in searches} == {503}
    assert codes == [200, 404]
    assert elapsed < 1


def _slow_down_searches(monkeypatch: pytest.MonkeyPatch, *slugs: str | None) -> None:
    """Usporava samo pretrage tih mesta; `None` je pretraga bez mesta i bez smeštaja."""
    from travelapi.search import service
    from travelapi.search.models import SearchParams

    original = service._filters

    def filters(conn: Any, params: SearchParams, *args: Any) -> tuple[str, dict[str, Any]]:
        where, values = original(conn, params, *args)
        slow = params.accommodation_id is None and params.destination_slug in slugs
        return (f"{where} AND {_SLOW} = 1" if slow else where), values

    monkeypatch.setattr(service, "_filters", filters)


def test_pretrage_bez_mesta_ostavljaju_tri_veze_ostalim_pretragama(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi import db
    from travelapi.config import settings

    with db.ingest_role(), db.transaction() as conn:
        row = conn.execute(
            "INSERT INTO accommodation (slug, name) VALUES ('rezervacija', 'Proba') RETURNING id"
        ).fetchone()
    assert row is not None
    monkeypatch.setattr(settings, "public_query_timeout_seconds", 3)
    _slow_down_searches(monkeypatch, None)
    with ThreadPoolExecutor(10) as executor:
        broad = [executor.submit(client.get, "/api/search") for _ in range(10)]
        time.sleep(1)
        assert len(_slow_queries()) == 3
        started = time.monotonic()
        codes = [
            client.get("/api/search", params=params).status_code
            for params in ({"destinationSlug": "hanioti"}, {"accommodationId": row["id"]})
        ]
        elapsed = time.monotonic() - started
        assert not any(search.done() for search in broad)
        assert {search.result().status_code for search in broad} == {503}
    assert codes == [200, 200]
    assert elapsed < 1


def test_pretrage_sa_mestom_smeju_svih_sest_veza(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi.config import settings

    monkeypatch.setattr(settings, "public_query_timeout_seconds", 3)
    _slow_down_searches(monkeypatch, "hanioti")
    with ThreadPoolExecutor(10) as executor:
        for _ in range(10):
            executor.submit(client.get, "/api/search?destinationSlug=hanioti")
        time.sleep(1)
        assert len(_slow_queries()) == 6


@pytest.mark.parametrize("broad", [0, 5])
def test_pretrage_cele_zemlje_ostavljaju_dve_veze_mestu_i_smestaju(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, broad: int
) -> None:
    """Četiri veze su zajedno za zemlje i za pretrage bez mesta."""
    from travelapi.config import settings

    monkeypatch.setattr(settings, "public_query_timeout_seconds", 3)
    _slow_down_searches(monkeypatch, None, "grcka")
    paths = ["/api/search"] * broad + ["/api/search?destinationSlug=grcka"] * 8
    with ThreadPoolExecutor(len(paths)) as executor:
        heavy = [executor.submit(client.get, path) for path in paths]
        time.sleep(1)
        assert len(_slow_queries()) == 4
        started = time.monotonic()
        codes = [
            client.get(f"/api/search?destinationSlug={slug}").status_code
            for slug in ("hanioti", "halkidiki")
        ]
        elapsed = time.monotonic() - started
        assert not any(search.done() for search in heavy)
        assert {search.result().status_code for search in heavy} == {503}
    assert codes == [200, 200]
    assert elapsed < 1
