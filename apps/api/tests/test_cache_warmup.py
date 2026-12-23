"""Zagrevanje keša posle uspešnog kruga (docs/design/brzina-v1.md, odeljak 7)."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from travelcore.enums import BoardType, ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "soleazur-grcka"
_TODAY = date(2097, 1, 1)
_JULY = date(2097, 7, 1)


@pytest.fixture(autouse=True)
def caching(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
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

    app.dependency_overrides[today_in_belgrade] = lambda: _TODAY
    # `force` traži i ADMIN ključ (bezbednost-v2 B2); ovi testovi rade kao operater.
    headers = {"X-Api-Key": settings.ingest_api_key, "X-Admin-Key": settings.admin_api_key}
    yield TestClient(app, headers=headers)
    app.dependency_overrides.clear()


def _ingest(client: TestClient, *places: str) -> int:
    """Po jedna ponuda za svako mesto, u novom krugu. Vraća `run_id`."""
    run_id: int = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    offers = [
        OfferIn(
            source_slug=_SLUG,
            external_id=f"zagrevanje-{n}",
            title=f"Ponuda {n}",
            url="https://soleazur.rs/ponuda",
            destination_raw=place,
            product_kind=ProductKind.PACKAGE,
            accommodation=AccommodationIn(name=f"Vila Proba {n}"),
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
        for n, place in enumerate(places)
    ]
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=offers)
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text
    return run_id


def _execute(query: str, **args: Any) -> None:
    from travelapi import db

    # Kao da je podatke promenio krug: upisuje samo korisnik upisa (bezbednost-v2 B1).
    with db.ingest_role(), db.transaction() as conn:
        conn.execute(query, args)


def _title(client: TestClient, query: str = "") -> str:
    title: str = client.get(f"/api/search?{query}").json()["data"][0]["title"]
    return title


# Upiti koje šalje forma: prazna, sa drugim brojem odraslih, sa državom i sa mestom.
_FROM_FORM = [
    "adults=2&transportMode=AGENCY",
    "adults=4&transportMode=AGENCY",
    "destinationSlug=grcka&adults=4&transportMode=AGENCY",
    "destinationSlug=hanioti&adults=2&transportMode=AGENCY",
]


def test_posetilac_dobija_unapred_izracunat_odgovor(client: TestClient) -> None:
    from travelapi.warmup import warm_up

    _ingest(client, "Hanioti")
    assert warm_up(_TODAY, lambda: False) > 0
    _execute("UPDATE offer SET title = 'Nov' WHERE title = 'Ponuda 0'")
    assert [_title(client, query) for query in _FROM_FORM] == ["Ponuda 0"] * 4
    assert _title(client, "destinationSlug=hanioti&adults=4") == "Nov"  # nije među zagrejanima


def test_mesta_se_biraju_po_broju_ponuda_i_svih_podredjenih(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi import warmup

    monkeypatch.setattr(warmup, "_PLACES", 2)
    _ingest(client, "Hanioti", "Hanioti", "Sarti", "Budva")
    _execute("UPDATE offer SET is_active = FALSE WHERE title = 'Ponuda 3'")
    slugs = [(p.destination_slug, p.adults) for p in warmup.popular_searches()]
    assert slugs == [
        (None, 2), (None, 1), (None, 3), (None, 4),
        ("grcka", 2), ("grcka", 1), ("grcka", 3), ("grcka", 4),
        ("halkidiki", 2), ("hanioti", 2),
    ]  # fmt: skip


def test_rok_je_duzi_od_javnog(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi.config import settings
    from travelapi.search import service
    from travelapi.warmup import warm_up

    _ingest(client, "Hanioti")
    monkeypatch.setattr(settings, "public_query_timeout_seconds", 0.1)
    original = service._filters

    def slow(*args: Any) -> tuple[str, dict[str, Any]]:
        where, values = original(*args)
        return f"{where} AND (SELECT 1 FROM pg_sleep(0.3)) = 1", values

    monkeypatch.setattr(service, "_filters", slow)
    assert client.get("/api/search").status_code == 503
    assert warm_up(_TODAY, lambda: False) > 0
    assert client.get("/api/search").status_code == 200


def test_spora_ili_pala_pretraga_ne_prekida_ostale(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi import warmup
    from travelapi.search.models import SearchParams
    from travelapi.search.service import search

    _ingest(client, "Hanioti")

    def broken(params: SearchParams, *args: Any, **kwargs: Any) -> Any:
        if params.destination_slug is None:
            raise psycopg.errors.QueryCanceled
        return search(params, *args, **kwargs)

    monkeypatch.setattr(warmup, "search", broken)
    planned = len(warmup.popular_searches())
    assert warmup.warm_up(_TODAY, lambda: False) == planned - 4


def test_zagrevanje_se_prekida_kad_podaci_postanu_stari(client: TestClient) -> None:
    from travelapi.warmup import warm_up

    _ingest(client, "Hanioti")
    assert warm_up(_TODAY, lambda: True) == 0


def test_obnova_zamenjuje_odgovor_a_posetilac_ne_ceka() -> None:
    from pydantic import BaseModel

    from travelapi.response_cache import ResponseCache

    class Body(BaseModel):
        text: str

    cache = ResponseCache()

    def read() -> bytes:
        return bytes(cache.get_or_make("a", lambda: Body(text="posetilac")).body)

    assert b"posetilac" in read()

    def make() -> Body:
        assert b"posetilac" in read()  # dok se nov računa, važi stari
        return Body(text="obnova")

    cache.refresh("a", make, timeout=1)
    assert b"obnova" in read()


def test_kad_se_zagreva() -> None:
    """Posle promene se čeka mir: preko noći se završi mnogo krugova jedan za drugim."""
    from travelapi.warmup import Schedule

    schedule = Schedule(quiet=30, every=1200)
    assert not schedule.due("v1", 0)
    assert not schedule.due("v1", 29)
    assert schedule.due("v1", 30)
    schedule.done("v1", 30)
    assert not schedule.due("v1", 100)
    assert not schedule.due("v2", 110)  # kraj kruga
    assert not schedule.due("v3", 135)  # još jedan, pa mir kreće ispočetka
    assert not schedule.due("v3", 160)
    assert schedule.due("v3", 165)
    schedule.done("v3", 165)
    assert not schedule.due("v3", 1364)
    assert schedule.due("v3", 1365)  # pre isteka keša


def test_zagrejano_se_obnavlja_pre_isteka() -> None:
    from travelapi.config import Settings

    settings = Settings()
    assert settings.warm_up_every_seconds < settings.response_cache_seconds
    assert settings.warm_up_query_timeout_seconds > settings.public_query_timeout_seconds


def test_api_sam_zagreva_posle_uspesnog_kruga(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ceo put: nit u pokrenutoj aplikaciji primeti kraj kruga i pripremi odgovor."""
    from travelapi import warmup
    from travelapi.app import app
    from travelapi.config import settings

    monkeypatch.setattr(settings, "response_cache_check_seconds", 0.05)
    monkeypatch.setattr(settings, "warm_up_quiet_seconds", 0.1)
    monkeypatch.setattr(warmup, "today_in_belgrade", lambda: _TODAY)
    monkeypatch.setattr(warmup, "_warmed_for", None)
    warmed = list[int]()
    original = warmup.warm_up

    def counted(*args: Any) -> int:
        done = original(*args)
        warmed.append(done)
        return done

    monkeypatch.setattr(warmup, "warm_up", counted)

    def wait_for(count: int) -> None:
        deadline = time.monotonic() + 15
        while len(warmed) < count:
            assert time.monotonic() < deadline, f"zagrevanje: {warmed}"
            time.sleep(0.05)

    run_id = _ingest(client, "Hanioti")
    def state() -> Any:
        return client.get("/internal/cache").json()

    assert state() == {"enabled": True, "warm": False}
    with TestClient(app):
        wait_for(1)
        wait_until_warm = time.monotonic() + 5
        while not state()["warm"]:
            assert time.monotonic() < wait_until_warm
            time.sleep(0.02)
        assert _title(client) == "Ponuda 0"
        _execute("UPDATE offer SET title = 'Iz novog kruga' WHERE title = 'Ponuda 0'")
        finished = client.post(f"/internal/runs/{run_id}/finish", json={"force": True})
        assert finished.json()["status"] == "OK"
        wait_for(2)
        _execute("UPDATE offer SET title = 'Posle zagrevanja' WHERE title = 'Iz novog kruga'")
        assert _title(client) == "Iz novog kruga"


def test_odmah_posle_kruga_kes_nije_zagrejan(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dnevni krug pita čim završi, a API verziju podataka inače pamti nekoliko sekundi."""
    from travelapi import warmup
    from travelapi.config import settings

    monkeypatch.setattr(settings, "response_cache_check_seconds", 60)
    monkeypatch.setattr(warmup, "_warmed_for", warmup._current_state())
    assert client.get("/internal/cache").json()["warm"] is True
    run_id = _ingest(client, "Hanioti")
    client.post(f"/internal/runs/{run_id}/finish", json={"force": True})
    assert client.get("/internal/cache").json()["warm"] is False
