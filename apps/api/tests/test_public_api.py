"""CORS, ograničenje zahteva i keš zaglavlje za javne `/api/*` rute."""

from __future__ import annotations

import os

import pytest
import uvicorn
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


def test_sastav_ima_strozije_ogranicenje(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretraga, detalji i poređenje sa decom ili sobama imaju svoje, niže ograničenje, uz opšte
    (bezbednost-v2 A2). Obični zahtevi istog posetioca se i dalje služe."""
    from travelapi.config import settings

    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 100)
    monkeypatch.setattr(settings, "api_party_rate_limit_per_minute", 3)
    monkeypatch.setattr("travelapi.rate_limit.time.monotonic", lambda: 1000.0)

    party = [
        f"{_INVALID}&childAges=5",
        f"{_INVALID}&rooms=2",
        "/api/offers/0?childAges=5",
    ]
    assert [api.get(url).status_code for url in party] == [422] * 3
    blocked = api.get("/api/compare?ids=0&childAges=7")
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "20"
    assert api.get(_INVALID).status_code == 422
    assert api.get("/api/offers/0").status_code == 422


#: Pretraga, detalji i poređenje; neispravan upit prolazi kroz sve slojeve, a ne dira bazu.
_PARTY_ROUTES = [_INVALID, "/api/offers/0?adults=2", "/api/compare?ids=0"]


def _party_codes(api: TestClient, monkeypatch: pytest.MonkeyPatch, url: str) -> list[int]:
    """Tri ista zahteva uz ograničenje sastava od dva u minuti."""
    from travelapi.config import settings

    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 100)
    monkeypatch.setattr(settings, "api_party_rate_limit_per_minute", 2)
    monkeypatch.setattr("travelapi.rate_limit.time.monotonic", lambda: 1000.0)
    return [api.get(url).status_code for _ in range(3)]


@pytest.mark.parametrize("route", _PARTY_ROUTES)
@pytest.mark.parametrize(
    "query", ["children=2", "children=x", "children=-1", "children=0&children=3"]
)
def test_broj_dece_ulazi_u_ogranicenje_sastava(
    api: TestClient, monkeypatch: pytest.MonkeyPatch, route: str, query: str
) -> None:
    """Web šalje broj dece (ZADATAK 112), pa i on uključuje solver (bezbednost-v2 A2).
    Neispravna vrednost se broji kao sastav, jer se broji pre provere."""
    assert _party_codes(api, monkeypatch, f"{route}&{query}") == [422, 422, 429]


@pytest.mark.parametrize("route", _PARTY_ROUTES)
@pytest.mark.parametrize("query", ["children=0", "children=", "children=00", "children=%200"])
def test_nula_dece_nije_sastav(
    api: TestClient, monkeypatch: pytest.MonkeyPatch, route: str, query: str
) -> None:
    assert _party_codes(api, monkeypatch, f"{route}&{query}") == [422] * 3


@pytest.mark.parametrize(
    "query", ["", "&children=0", "&children=2", "&rooms=1", "&destinationSlug=hanioti"]
)
def test_predlozi_su_uvek_u_strozem_ogranicenju(
    api: TestClient, monkeypatch: pytest.MonkeyPatch, query: str
) -> None:
    """Jedan zahtev za predloge pokreće i do sedam pretraga, pa se uvek broji kao sastav, i bez
    dece i soba (PORUKA 112, ZADATAK 128)."""
    assert _party_codes(api, monkeypatch, f"/api/search/suggestions?adults=0{query}") == [
        422,
        422,
        429,
    ]
    assert api.get(_INVALID).status_code == 422  # obična pretraga istog posetioca i dalje prolazi


def test_predlozi_dele_strozije_ogranicenje_sa_sastavom(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi.config import settings

    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 100)
    monkeypatch.setattr(settings, "api_party_rate_limit_per_minute", 2)
    monkeypatch.setattr("travelapi.rate_limit.time.monotonic", lambda: 1000.0)
    assert api.get("/api/search/suggestions?adults=0").status_code == 422
    assert api.get(f"{_INVALID}&children=1").status_code == 422
    assert api.get("/api/offers/0?rooms=1").status_code == 429


#: Primer vrednosti za svako polje sastava, kako stoji u upitu. Kad `PartyParams` dobije novo
#: polje, test ispod pada dok se ovde ne doda, pa i `_is_party` mora da ga razvrsta.
_PARTY_SAMPLES = {"adults": "3", "childAges": "5", "children": "1", "rooms": "1"}


def test_ogranicenje_sastava_zna_sva_polja_koja_ukljucuju_solver() -> None:
    from starlette.requests import Request
    from starlette.types import Scope

    from travelapi.offer.models import CompareParams, OfferParams
    from travelapi.rate_limit import _is_party
    from travelapi.search.models import PartyParams, SearchParams

    fields = {field.alias or name for name, field in PartyParams.model_fields.items()}
    assert fields == set(_PARTY_SAMPLES)
    for params in (SearchParams, OfferParams, CompareParams):
        assert params.has_party is PartyParams.has_party

    for path in ("/api/search", "/api/offers/1", "/api/compare"):
        for key, value in _PARTY_SAMPLES.items():
            raw: object = [value] if key == "childAges" else value
            solver = PartyParams.model_validate({key: raw}).has_party
            scope: Scope = {
                "type": "http",
                "method": "GET",
                "path": path,
                "query_string": f"{key}={value}".encode(),
                "headers": [],
            }
            assert _is_party(Request(scope)) is solver, (path, key)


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


def _behind_uvicorn(address: str) -> TestClient:
    """Aplikacija kako je uvicorn stvarno pokreće, sa konekcijom sa te adrese."""
    config = uvicorn.Config(
        "travelapi.app:app", forwarded_allow_ips="127.0.0.1,10.0.0.5", log_config=None
    )
    config.load()
    return TestClient(config.loaded_app, client=(address, 50000))


def test_posetioci_preko_web_servera_imaju_odvojena_ogranicenja(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from travelapi.config import settings

    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    monkeypatch.setattr("travelapi.rate_limit.time.monotonic", lambda: 1000.0)
    web = _behind_uvicorn("10.0.0.5")

    def codes(forwarded: str) -> list[int]:
        headers = {"X-Forwarded-For": forwarded}
        return [web.get(_INVALID, headers=headers).status_code for _ in range(3)]

    assert codes("1.1.1.1") == [422, 422, 429]
    assert codes("2.2.2.2") == [422, 422, 429]
    # Proxy dopisuje pravu adresu na kraj; ono što je posetilac sam poslao ostaje levo od nje.
    assert codes("9.9.9.9, 1.1.1.1") == [429] * 3
    # I kad zahtev weba prođe kroz proxy, adresa web servera se preskače.
    assert codes("2.2.2.2, 10.0.0.5") == [429] * 3


def test_lazno_zaglavlje_spolja_se_ignorise(monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi.config import settings

    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    monkeypatch.setattr("travelapi.rate_limit.time.monotonic", lambda: 1000.0)
    stranger = _behind_uvicorn("6.6.6.6")
    codes = [
        stranger.get(_INVALID, headers={"X-Forwarded-For": f"1.1.1.{n}"}).status_code
        for n in range(3)
    ]
    assert codes == [422, 422, 429]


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
