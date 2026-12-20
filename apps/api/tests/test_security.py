"""Bezbednost javnog API-ja (docs/design/bezbednost-v1.md). Bez baze."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

_SECRET = "k" * 32
_PUBLIC_WEB = ["https://primer.rs"]
_PUBLIC_DATABASE = "postgresql://app:x@db.primer.rs:5432/kudaputujem"


@pytest.fixture
def api() -> TestClient:
    from travelapi.app import app

    return TestClient(app, raise_server_exceptions=False)


def _settings(**values: Any) -> Any:
    from travelapi.config import Settings

    local: dict[str, Any] = {
        "database_url": "postgresql://kudaputujem:x@localhost:5432/kudaputujem",
        "cors_allowed_origins": ["http://localhost:3000"],
        "ingest_api_key": "dev-ingest-key",
        "admin_api_key": "dev-admin-key",
    }
    values = {**local, **values}
    # Bez `.env` fajla: test ne sme da zavisi od podešavanja na računaru.
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


# --------------------------------------------------------------------------- ključevi


def test_razvojni_kljucevi_rade_na_svom_racunaru() -> None:
    _settings().require_strong_keys()


def test_api_se_ne_pokrece_sa_slabim_kljucem(monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi import app as module

    monkeypatch.setattr(module, "settings", _settings(cors_allowed_origins=_PUBLIC_WEB))
    with pytest.raises(ValueError, match="INGEST_API_KEY"):
        module.create_app()


@pytest.mark.parametrize(
    "public", [{"cors_allowed_origins": _PUBLIC_WEB}, {"database_url": _PUBLIC_DATABASE}]
)
@pytest.mark.parametrize("name", ["ingest_api_key", "admin_api_key"])
@pytest.mark.parametrize("key", ["dev-ingest-key", "dev-admin-key", "k" * 31])
def test_javni_sajt_ne_radi_sa_slabim_kljucem(public: dict[str, Any], name: str, key: str) -> None:
    keys = {"ingest_api_key": _SECRET, "admin_api_key": _SECRET[::-1] + "a"}
    with pytest.raises(ValueError, match=name.upper()):
        _settings(**public, **{**keys, name: key}).require_strong_keys()


def test_javni_sajt_trazi_dva_razlicita_kljuca() -> None:
    public = _settings(
        cors_allowed_origins=_PUBLIC_WEB, ingest_api_key=_SECRET, admin_api_key=_SECRET
    )
    with pytest.raises(ValueError, match="razlikuju"):
        public.require_strong_keys()
    public.admin_api_key = "a" * 32
    public.require_strong_keys()


def test_prazan_kljuc_se_odbija_i_lokalno() -> None:
    """Zahtev bez zaglavlja bi inače bio jednak praznom ključu i ušao."""
    with pytest.raises(ValidationError):
        _settings(ingest_api_key="")


@pytest.mark.parametrize("key", [None, b"", b"pogresan", "ključ".encode()])
def test_bez_ispravnog_kljuca_je_401(api: TestClient, key: bytes | None) -> None:
    headers = {} if key is None else {b"X-Api-Key": key}
    for path in ("/internal/runs", "/admin/bilo-sta"):
        assert api.post(path, headers=headers).status_code == 401


# --------------------------------------------------------------------------- dokumentacija


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_sema_se_ne_vidi_na_javnom_sajtu(monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    """Šema nabraja i `/internal/*` rute."""
    from travelapi import app as module

    assert TestClient(module.create_app()).get(path).status_code == 200
    public = _settings(
        cors_allowed_origins=_PUBLIC_WEB, ingest_api_key=_SECRET, admin_api_key="a" * 32
    )
    monkeypatch.setattr(module, "settings", public)
    assert TestClient(module.create_app()).get(path).status_code == 404


# --------------------------------------------------------------------------- telo zahteva


@pytest.fixture
def small_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi.config import settings

    monkeypatch.setattr(settings, "max_request_bytes", 1000)


def _key() -> dict[str, str]:
    from travelapi.config import settings

    return {"X-Api-Key": settings.ingest_api_key, "Content-Type": "application/json"}


@pytest.mark.usefixtures("small_limit")
def test_preveliko_telo_je_413(api: TestClient) -> None:
    body = json.dumps({"x": "a" * 1000})
    response = api.post("/internal/runs", content=body, headers=_key())
    assert (response.status_code, response.json()["code"]) == (413, "payload_too_large")


@pytest.mark.usefixtures("small_limit")
def test_preveliko_telo_bez_prijavljene_duzine_je_413(api: TestClient) -> None:
    read = 0

    def chunks() -> Iterator[bytes]:
        nonlocal read
        for _ in range(100):
            read += 1
            yield b"a" * 100

    assert api.post("/internal/runs", content=chunks(), headers=_key()).status_code == 413


@pytest.mark.usefixtures("small_limit")
def test_telo_do_granice_prolazi(api: TestClient) -> None:
    body = json.dumps({"x": "a" * (1000 - len('{"x": ""}'))})
    assert len(body) == 1000
    # 400: telo je pročitano, a sadržaj ne odgovara modelu.
    assert api.post("/internal/runs", content=body, headers=_key()).status_code == 400


# --------------------------------------------------------------------------- zaglavlja


@pytest.mark.parametrize(
    "path", ["/api/search?adults=0", "/internal/runs", "/go/0", "/nema", "/api/compare"]
)
def test_bezbednosna_zaglavlja_na_svakom_odgovoru(api: TestClient, path: str) -> None:
    headers = api.get(path).headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert headers["strict-transport-security"] == "max-age=31536000"


# --------------------------------------------------------------------------- ograničenje zahteva


def _statuses(client_host: str, count: int) -> list[int]:
    from travelapi.app import app

    api = TestClient(app, client=(client_host, 1))
    return [api.get("/api/search?adults=0").status_code for _ in range(count)]


def test_ipv6_mreza_je_jedan_posetilac(monkeypatch: pytest.MonkeyPatch) -> None:
    """Jedan priključak dobija /64, pa bi sa novom adresom po zahtevu ograničenje nestalo."""
    from travelapi.config import settings

    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    monkeypatch.setattr("travelapi.rate_limit.time.monotonic", lambda: 1000.0)
    assert _statuses("2001:db8:1:1::1", 1) + _statuses("2001:db8:1:1:a:b:c:d", 2) == [422, 422, 429]
    assert _statuses("2001:db8:1:2::1", 1) == [422]


@pytest.mark.parametrize(
    ("host", "key"),
    [
        ("203.0.113.7", "203.0.113.7"),
        ("::ffff:203.0.113.7", "203.0.113.7"),
        ("2001:db8:1:1:a::9", "2001:db8:1:1::"),
        ("testclient", "testclient"),
    ],
)
def test_kljuc_posetioca(host: str, key: str) -> None:
    from travelapi.visitor import visitor_key

    assert visitor_key(host) == key
