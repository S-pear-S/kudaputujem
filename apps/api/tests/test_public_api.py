"""CORS, ograničenje zahteva i keš zaglavlje za javne `/api/*` rute."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="nema DATABASE_URL")

_WEB = "http://localhost:3000"
# Neispravan upit: prolazi kroz sve slojeve, a ne dira bazu.
_INVALID = "/api/search?adults=0"


@pytest.fixture
def api() -> TestClient:
    from travelapi.app import app

    return TestClient(app)


def _preflight(api: TestClient, origin: str, method: str = "GET") -> tuple[int, str | None]:
    response = api.options(
        "/api/search", headers={"Origin": origin, "Access-Control-Request-Method": method}
    )
    return response.status_code, response.headers.get("access-control-allow-origin")


def test_preflight_sa_dozvoljenog_origina(api: TestClient) -> None:
    assert _preflight(api, _WEB) == (200, _WEB)


@pytest.mark.parametrize(
    "origin", ["https://zlo.rs", "http://localhost:3001", "https://localhost:3000", "null"]
)
def test_preflight_sa_nedozvoljenog_origina(api: TestClient, origin: str) -> None:
    assert _preflight(api, origin) == (400, None)


def test_samo_get_je_dozvoljen(api: TestClient) -> None:
    assert _preflight(api, _WEB, method="POST")[0] == 400


def test_429_posle_praga(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi.config import settings

    now = 1000.0
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 3)
    monkeypatch.setattr("travelapi.rate_limit.time.monotonic", lambda: now)

    assert [api.get(_INVALID).status_code for _ in range(3)] == [422] * 3

    blocked = api.get(_INVALID, headers={"Origin": _WEB})
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "rate_limited"
    assert blocked.headers["retry-after"] == "20"  # prozor se završava u 1020
    assert blocked.headers["access-control-allow-origin"] == _WEB
    assert "cache-control" not in blocked.headers

    assert _preflight(api, _WEB)[0] == 200  # preflight se ne broji

    now = 1021.0
    assert api.get(_INVALID).status_code == 422


def test_ogranicenje_vazi_samo_za_javne_rute(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi.config import settings

    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 1)
    codes = [api.post("/internal/runs", headers={"X-Api-Key": "x"}).status_code for _ in range(5)]
    assert codes == [401] * 5


def test_adrese_se_broje_odvojeno() -> None:
    from travelapi.rate_limit import FixedWindowLimiter

    limiter = FixedWindowLimiter()
    assert limiter.retry_after("1.1.1.1", 1, now=0) is None
    assert limiter.retry_after("2.2.2.2", 1, now=0) is None
    assert limiter.retry_after("1.1.1.1", 1, now=0) == 60


@needs_db
def test_odgovor_pretrage_nosi_kes_zaglavlje(client: TestClient) -> None:
    response = client.get("/api/search", headers={"Origin": _WEB})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=60"
    assert "Origin" in response.headers["vary"]
    assert response.headers["access-control-allow-origin"] == _WEB


@needs_db
def test_greska_se_ne_kesira(client: TestClient) -> None:
    assert "cache-control" not in client.get(_INVALID).headers
    missing = client.get("/api/search?destinationSlug=nema-me")
    assert missing.status_code == 404
    assert "cache-control" not in missing.headers


@pytest.fixture
def client(api: TestClient) -> TestClient:
    return api
