"""Keš odgovora u memoriji API-ja (docs/design/brzina-v1.md, odeljak 7)."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from threading import Event
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from pydantic import BaseModel
from travelcore.enums import BoardType, ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "soleazur-grcka"
_JULY = date(2097, 7, 1)
_WEB = "http://localhost:3000"
_today = {"value": date(2097, 1, 1)}


@pytest.fixture(autouse=True)
def caching(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Ostali testovi rade bez keša (conftest.py). Ovde se verzija proverava na svaki zahtev."""
    from travelapi.config import settings
    from travelapi.response_cache import cache

    monkeypatch.setattr(settings, "response_cache_seconds", 1500)
    monkeypatch.setattr(settings, "response_cache_check_seconds", 0)
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.search.router import today_in_belgrade

    _today["value"] = date(2097, 1, 1)
    app.dependency_overrides[today_in_belgrade] = lambda: _today["value"]
    # `force` traži i ADMIN ključ (bezbednost-v2 B2); ovi testovi rade kao operater.
    headers = {"X-Api-Key": settings.ingest_api_key, "X-Admin-Key": settings.admin_api_key}
    yield TestClient(app, headers=headers)
    app.dependency_overrides.clear()


def _execute(query: str, **args: Any) -> list[dict[str, Any]]:
    """Priprema testa radi pod vlasnikom baze: API nema sva ova prava."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query, args)
        return cursor.fetchall() if cursor.description else []


def _start(client: TestClient) -> int:
    run_id: int = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    return run_id


def _finish(client: TestClient, run_id: int, **fields: Any) -> str:
    response = client.post(f"/internal/runs/{run_id}/finish", json=fields)
    status: str = response.json()["status"]
    return status


@pytest.fixture
def offer_id(client: TestClient) -> int:
    offer = OfferIn(
        source_slug=_SLUG,
        external_id="kes",
        title="Stari naslov",
        url="https://soleazur.rs/kes",
        destination_raw="Hanioti",
        product_kind=ProductKind.PACKAGE,
        accommodation=AccommodationIn(name="Vila Plava Laguna"),
        board_type=BoardType.BB,
        transport_type=TransportType.BUS,
        departures=[
            DepartureIn(
                start_date=_JULY,
                end_date=_JULY + timedelta(days=10),
                transport_type=TransportType.BUS,
                prices=[PriceIn(room_code="1/2", amount=Decimal(100), currency="EUR")],
            )
        ],
    )
    batch = IngestBatch(run_id=_start(client), source_slug=_SLUG, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text
    found: int = _execute("SELECT id FROM offer WHERE title = 'Stari naslov'")[0]["id"]
    return found


def _titles(client: TestClient, offer_id: int, **params: Any) -> tuple[str, str]:
    (card,) = client.get("/api/search", params=params).json()["data"]
    return card["title"], client.get(f"/api/offers/{offer_id}", params=params).json()["title"]


_OLD = ("Stari naslov", "Stari naslov")
_NEW = ("Nov naslov", "Nov naslov")


def _rename() -> None:
    _execute("UPDATE offer SET title = 'Nov naslov' WHERE title = 'Stari naslov'")


def test_isti_upit_drugi_put_je_iz_kesa(client: TestClient, offer_id: int) -> None:
    assert _titles(client, offer_id) == _OLD
    _rename()
    assert _titles(client, offer_id) == _OLD
    assert _titles(client, offer_id, adults=2) == _OLD  # podrazumevana vrednost je isti upit
    assert _titles(client, offer_id, adults=4) == _NEW  # drugi upit ima svoj odgovor


def test_predlozi_mesta_su_iz_kesa(client: TestClient) -> None:
    def name() -> str:
        found: str = client.get("/api/destinations?q=hanioti").json()["data"][0]["nameSr"]
        return found

    assert name() == "Hanioti"
    _execute("UPDATE destination SET name_sr = 'Hanioti 2' WHERE slug = 'hanioti'")
    try:
        assert name() == "Hanioti"
    finally:
        _execute("UPDATE destination SET name_sr = 'Hanioti' WHERE slug = 'hanioti'")


@pytest.mark.parametrize(
    ("fields", "status", "titles"),
    [
        ({"status": "OK", "force": True}, "OK", _NEW),
        ({"status": "FAILED"}, "FAILED", _OLD),
        ({"status": "OK", "pages_fetched": 1, "failed_pages": ["a", "b"]}, "SUSPECT", _OLD),
    ],
)
def test_kes_se_brise_na_kraju_uspesnog_kruga(
    client: TestClient, offer_id: int, fields: dict[str, Any], status: str, titles: tuple[str, str]
) -> None:
    run_id = _execute("SELECT max(id) AS id FROM crawl_run")[0]["id"]
    assert _titles(client, offer_id) == _OLD
    _rename()
    assert _finish(client, run_id, **fields) == status
    assert _titles(client, offer_id) == titles


def test_kes_se_brise_kad_se_primeni_nov_kurs(client: TestClient, offer_id: int) -> None:
    from travelapi import db
    from travelapi.pricing.price_index import apply_latest_rates

    def apply() -> dict[str, Any]:
        # Nov kurs primenjuje krug, pod korisnikom upisa (bezbednost-v2 B1).
        with db.ingest_role():
            return dict(apply_latest_rates())

    apply()
    assert _titles(client, offer_id) == _OLD
    _rename()
    assert apply() == {}
    assert _titles(client, offer_id) == _OLD  # kurs je isti
    _execute(
        "INSERT INTO exchange_rate (currency, rate_date, rate_rsd) "
        "VALUES ('EUR', DATE '2097-01-01', 118)"
    )
    try:
        assert "EUR" in apply()
        assert _titles(client, offer_id) == _NEW
    finally:
        _execute("DELETE FROM exchange_rate WHERE rate_date = DATE '2097-01-01'")


def test_uklonjena_agencija_nestaje_odmah(client: TestClient, offer_id: int) -> None:
    """Uklanjanje na zahtev agencije ne čeka istek keša (ADR 0006, posledice)."""
    assert _titles(client, offer_id) == _OLD
    _execute("UPDATE source SET is_enabled = FALSE WHERE slug = %(slug)s", slug=_SLUG)
    try:
        assert client.get("/api/search").json()["data"] == []
        assert client.get(f"/api/offers/{offer_id}").status_code == 404
    finally:
        _execute("UPDATE source SET is_enabled = TRUE WHERE slug = %(slug)s", slug=_SLUG)


def test_nov_dan_je_nov_odgovor(client: TestClient, offer_id: int) -> None:
    assert _titles(client, offer_id) == _OLD
    _rename()
    _today["value"] += timedelta(days=1)
    assert _titles(client, offer_id) == _NEW


def test_odgovor_iz_kesa_je_istovetan(
    client: TestClient, offer_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi.config import settings

    for path in (
        "/api/search",
        f"/api/offers/{offer_id}",
        f"/api/compare?ids={offer_id}",
        "/api/destinations?q=ha",
    ):
        first, second = client.get(path), client.get(path)
        monkeypatch.setattr(settings, "response_cache_seconds", 0)
        plain = client.get(path)
        monkeypatch.setattr(settings, "response_cache_seconds", 1500)
        assert first.content == second.content == plain.content
        assert dict(first.headers) == dict(second.headers) == dict(plain.headers)


@pytest.mark.parametrize("origin", [None, _WEB, "https://zlo.rs"])
def test_zaglavlja_za_cdn(client: TestClient, offer_id: int, origin: str | None) -> None:
    for path in (
        "/api/search",
        f"/api/offers/{offer_id}",
        f"/api/compare?ids={offer_id}",
        "/api/destinations?q=ha",
    ):
        headers = client.get(path, headers={"Origin": origin} if origin else {}).headers
        assert headers["cache-control"] == "public, max-age=60"
        assert headers["cdn-cache-control"] == "public, max-age=300, stale-while-revalidate=3600"
        # Cloudflare ne gleda `Vary: Origin`: jedan odgovor bez ovoga bi svima pokvario predloge.
        assert headers["access-control-allow-origin"] == _WEB
    missing = client.get("/api/offers/9223372036854775807").headers
    assert "cdn-cache-control" not in missing
    assert "cache-control" not in missing


def test_ukupna_starost_je_najvise_sat_i_po() -> None:
    from travelapi.config import Settings

    fields = Settings.model_fields
    total = sum(
        fields[name].default
        for name in ("response_cache_seconds", "cdn_cache_seconds", "cdn_stale_seconds")
    )
    assert total <= 90 * 60


class _Body(BaseModel):
    text: str


def _count(calls: list[str], text: str) -> _Body:
    calls.append(text)
    return _Body(text=text)


def test_rok_i_velicina(monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi.config import settings
    from travelapi.response_cache import _ENTRY_OVERHEAD, ResponseCache

    now = 1000.0
    monkeypatch.setattr("travelapi.response_cache.time.monotonic", lambda: now)
    cache, calls = ResponseCache(), list[str]()

    def get(key: str, size: int = 10) -> None:
        cache.get_or_make(key, lambda: _count(calls, key * size))

    get("a")
    now += 1499
    get("a")
    assert len(calls) == 1
    now += 2
    get("a")
    assert len(calls) == 2

    # Staje dva od tri: izlazi onaj koji najduže nije tražen. Svaki unos nosi i stalni dodatak.
    monkeypatch.setattr(settings, "response_cache_max_bytes", 250 + 2 * _ENTRY_OVERHEAD)
    calls.clear()
    cache.clear()
    for key in ("a", "b", "a", "c", "a", "c", "b"):
        get(key, 100)
    assert [call[0] for call in calls] == ["a", "b", "c", "b"]
    get("d", 3000)  # veći od celog keša: ne ulazi i ne izbacuje ostale
    get("b", 100)
    assert len(calls) == 5


def test_greska_se_ne_pamti() -> None:
    from travelapi.response_cache import ResponseCache

    cache, calls = ResponseCache(), list[str]()

    def fail() -> _Body:
        raise ValueError

    with pytest.raises(ValueError):
        cache.get_or_make("a", fail)
    cache.get_or_make("a", lambda: _count(calls, "a"))
    assert calls == ["a"]


def test_presiroka_pretraga_se_pamti_krace(monkeypatch: pytest.MonkeyPatch) -> None:
    """Greška iz `remember` se pamti 10 minuta (bezbednost-v2 A2); ostale greške ne."""
    from travelapi.errors import NotFoundError, SearchTooBroadError
    from travelapi.response_cache import ResponseCache

    now = 1000.0
    monkeypatch.setattr("travelapi.response_cache.time.monotonic", lambda: now)
    cache, calls = ResponseCache(), list[str]()

    def too_broad() -> _Body:
        calls.append("422")
        raise SearchTooBroadError

    def ask() -> None:
        with pytest.raises(SearchTooBroadError) as raised:
            cache.get_or_make("a", too_broad, remember=(SearchTooBroadError,))
        assert raised.value.code == "search_too_broad"

    ask()
    now += 599
    ask()
    assert calls == ["422"]
    now += 2
    ask()
    assert calls == ["422", "422"]

    def missing() -> _Body:
        calls.append("404")
        raise NotFoundError("Ponuda")

    for _ in range(2):
        with pytest.raises(NotFoundError):
            cache.get_or_make("b", missing, remember=(SearchTooBroadError,))
    assert calls.count("404") == 2


def test_odgovor_racunat_preko_kraja_kruga_se_ne_pamti() -> None:
    """Upit je pročitao staro stanje, a krug je završen pre nego što je odgovor upisan u keš."""
    from travelapi import db
    from travelapi.response_cache import ResponseCache, data_changed

    cache, calls = ResponseCache(), list[str]()

    def slow() -> _Body:
        with db.ingest_role(), db.transaction() as conn:
            data_changed(conn)
        cache.get_or_make("drugi", lambda: _Body(text="drugi posetilac vidi novu verziju"))
        return _count(calls, "staro")

    cache.get_or_make("a", slow)
    cache.get_or_make("a", lambda: _count(calls, "novo"))
    assert calls == ["staro", "novo"]


def test_bez_provere_verzije_sajt_i_dalje_radi(monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi.response_cache import ResponseCache

    cache, calls = ResponseCache(), list[str]()
    cache.get_or_make("a", lambda: _count(calls, "a"))

    def broken() -> None:
        raise psycopg.OperationalError("baza ne radi")

    monkeypatch.setattr("travelapi.response_cache._read_version", broken)
    cache.get_or_make("a", lambda: _count(calls, "a"))
    assert calls == ["a"]


def test_isti_upit_u_isto_vreme_racuna_samo_jedan() -> None:
    """Bez ovoga posle svakog brisanja keša svi posetioci pokrenu istu tešku pretragu, pa nijedna
    ne stigne pre roka i keš ostane prazan."""
    from travelapi.response_cache import ResponseCache

    cache, calls = ResponseCache(), list[str]()

    def slow() -> _Body:
        time.sleep(0.3)
        if not calls:
            calls.append("greska")
            raise ValueError
        return _count(calls, "a")

    with ThreadPoolExecutor(8) as executor:
        asked = [executor.submit(cache.get_or_make, "a", slow) for _ in range(8)]
        failed = [future.exception() for future in asked]
    # Prvi je pao, sledeći je računao ponovo, a ostali su dobili njegov odgovor.
    assert calls == ["greska", "a"]
    assert sum(error is not None for error in failed) == 1
    assert cache._making == {}


def test_cekanje_na_tudj_odgovor_ima_rok(monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi.config import settings
    from travelapi.errors import QueryTimeoutError
    from travelapi.response_cache import ResponseCache

    monkeypatch.setattr(settings, "public_query_timeout_seconds", 0.2)
    cache, finish = ResponseCache(), Event()

    def stuck() -> _Body:
        finish.wait(10)
        return _Body(text="a")

    with ThreadPoolExecutor(1) as executor:
        first = executor.submit(cache.get_or_make, "a", stuck)
        while not cache._making:
            time.sleep(0.01)
        with pytest.raises(QueryTimeoutError):
            cache.get_or_make("a", lambda: _Body(text="b"))
        assert cache.get_or_make("c", lambda: _Body(text="c")).body == b'{"text":"c"}'
        finish.set()
        first.result()


def test_zapamcena_greska_ne_drzi_okvire_funkcije() -> None:
    """Keš ne čuva izuzetak sa tragom, jer trag drži lokalne promenljive (ZADATAK 117).

    U pretrazi su to sve pročitane cene, a kod različitih upita ostaju u memoriji do isteka.
    """
    import gc
    import weakref

    from travelapi.errors import SearchTooBroadError
    from travelapi.response_cache import ResponseCache

    cache = ResponseCache()

    class _Prices:
        pass

    alive: list[weakref.ref[_Prices]] = []

    def too_broad() -> _Body:
        prices = _Prices()
        alive.append(weakref.ref(prices))
        raise SearchTooBroadError

    with pytest.raises(SearchTooBroadError) as first:
        cache.get_or_make("a", too_broad, remember=(SearchTooBroadError,))
    del first
    gc.collect()
    assert alive[0]() is None


def test_svaki_pogodak_dobija_nov_izuzetak() -> None:
    from travelapi.errors import SearchTooBroadError
    from travelapi.response_cache import ResponseCache

    cache, calls = ResponseCache(), list[str]()

    def too_broad() -> _Body:
        calls.append("422")
        raise SearchTooBroadError

    with pytest.raises(SearchTooBroadError):
        cache.get_or_make("a", too_broad, remember=(SearchTooBroadError,))
    hits = []
    for _ in range(2):
        with pytest.raises(SearchTooBroadError) as raised:
            cache.get_or_make("a", too_broad, remember=(SearchTooBroadError,))
        assert raised.value.code == "search_too_broad"
        assert raised.value.status_code == 422
        hits.append(raised.value)
    assert calls == ["422"]
    assert hits[0] is not hits[1]


def test_mnogo_malih_unosa_ne_prolazi_ispod_granice(monkeypatch: pytest.MonkeyPatch) -> None:
    """Uz dužinu tela svaki unos nosi i stalni dodatak (ključ, zapis), pa granica važi."""
    from travelapi.config import settings
    from travelapi.errors import SearchTooBroadError
    from travelapi.response_cache import ResponseCache

    monkeypatch.setattr(settings, "response_cache_max_bytes", 5_000)
    cache = ResponseCache()

    def too_broad() -> _Body:
        raise SearchTooBroadError("kratko")

    for key in range(100):
        with pytest.raises(SearchTooBroadError):
            cache.get_or_make(key, too_broad, remember=(SearchTooBroadError,))
    assert len(cache._entries) < 20
