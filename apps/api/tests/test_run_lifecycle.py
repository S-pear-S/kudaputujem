"""Nekoliko dana skrepovanja jednog izvora: šta se gasi, a šta ne."""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal

import psycopg
import pytest
from fastapi.testclient import TestClient
from travelcore.enums import ProductKind
from travelcore.models import (
    AccommodationIn,
    CellCounts,
    DepartureIn,
    IngestBatch,
    OfferIn,
    PriceIn,
    RunMetrics,
)

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "oktopod-grcka"
_SITE = "https://www.oktopod.rs/sr/putovanje"


@pytest.fixture
def client() -> TestClient:
    from travelapi.app import app
    from travelapi.config import settings

    # `force` traži i ADMIN ključ (bezbednost-v2 B2); ovi testovi rade kao operater.
    headers = {"X-Api-Key": settings.ingest_api_key, "X-Admin-Key": settings.admin_api_key}
    return TestClient(app, headers=headers)


@pytest.fixture
def small_source() -> Iterator[None]:
    """Izvor od koga se ocekuje bar jedna ponuda, pa odlucuje samo poredjenje sa ranijim."""
    change = "UPDATE source SET expected_min_items = %s WHERE slug = %s"
    with psycopg.connect(DATABASE_URL or "", autocommit=True) as owner:
        before = owner.execute(
            "SELECT expected_min_items FROM source WHERE slug = %s", (_SLUG,)
        ).fetchone()
        assert before is not None
        owner.execute(change, (1, _SLUG))
        yield
        owner.execute(change, (before[0], _SLUG))


def _offers(numbers: range, *, price: int = 100, departures: int = 2) -> list[OfferIn]:
    first = date(2099, 7, 1)
    return [
        OfferIn(
            source_slug=_SLUG,
            external_id=f"krug-{n}",
            product_kind=ProductKind.PACKAGE,
            title=f"Probna ponuda {n}",
            url=f"{_SITE}/probna/{n}",
            destination_raw="Hanioti",
            accommodation=AccommodationIn(name=f"Probni smeštaj {n}"),
            departures=[
                DepartureIn(
                    start_date=first + timedelta(days=10 * d),
                    end_date=first + timedelta(days=10 * d + 10),
                    prices=[PriceIn(room_code="1/2", capacity_adults=2, amount=Decimal(price))],
                )
                for d in range(departures)
            ],
        )
        for n in numbers
    ]


def _start(client: TestClient) -> int:
    run_id: int = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    return run_id


def _day(client: TestClient, offers: list[OfferIn], **finish: object) -> tuple[str, int]:
    """Jedan ceo krug. Vraća ishod i broj ugašenih ponuda."""
    run_id = _start(client)
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=offers)
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json")).json()
    assert result["failed"] == 0
    body = {"status": "OK", "items_found": len(offers), **finish}
    response = client.post(f"/internal/runs/{run_id}/finish", json=body)
    assert response.status_code == 200, response.text
    return response.json()["status"], response.json()["items_expired"]


def test_unchanged_offers_count_as_seen(client: TestClient) -> None:
    assert _day(client, _offers(range(50))) == ("OK", 0)
    assert _day(client, _offers(range(50))) == ("OK", 0)
    assert _day(client, _offers(range(40))) == ("OK", 10)


def test_real_drop_is_suspect_and_expires_nothing(client: TestClient) -> None:
    # Prosek ide preko poslednjih 5 krugova, pa ih test sve popuni.
    for _ in range(5):
        assert _day(client, _offers(range(200))) == ("OK", 0)
    assert _day(client, _offers(range(40))) == ("SUSPECT", 0)


@pytest.mark.parametrize(
    ("usual", "seen", "status"),
    [(50, 25, "SUSPECT"), (50, 26, "OK"), (2, 1, "SUSPECT")],
    ids=["tacno-pola", "malo-vise-od-pola", "dve-pa-jedna"],
)
@pytest.mark.usefixtures("small_source")
def test_exactly_half_is_suspect(client: TestClient, usual: int, seen: int, status: str) -> None:
    """Kad nestane jedna od dve strane kataloga, ostane bas pola (ZADATAK 156)."""
    for _ in range(5):
        assert _day(client, _offers(range(usual))) == ("OK", 0)
    expired = usual - seen if status == "OK" else 0
    assert _day(client, _offers(range(seen))) == (status, expired)


def test_offers_from_failed_pages_are_not_expired(client: TestClient) -> None:
    assert _day(client, _offers(range(50))) == ("OK", 0)
    failed = [f"{_SITE}/probna/{n}" for n in (48, 49)]
    day = _day(client, _offers(range(45)), pages_fetched=48, failed_pages=failed)
    assert day == ("OK", 3)  # 45, 46 i 47 su nestale, a 48 i 49 nisu viđene


@pytest.mark.parametrize(("failed", "status"), [(10, "OK"), (11, "SUSPECT")])
def test_too_many_failed_pages_make_the_run_suspect(
    client: TestClient, failed: int, status: str
) -> None:
    """Prag je 20%: 10 od 50 stranica prolazi, 11 ne."""
    pages = [f"{_SITE}/pala/{n}" for n in range(failed)]
    day = _day(client, _offers(range(50)), pages_fetched=50 - failed, failed_pages=pages)
    assert day == (status, 0)


def _check(
    client: TestClient, offers: list[OfferIn], cells: CellCounts | None = None
) -> tuple[int, list[str]]:
    run_id = _start(client)
    metrics = RunMetrics.of(offers, cells).model_dump(mode="json")
    if cells is None:
        del metrics["cells"]  # krug pre nego što su adapteri brojali ćelije
    response = client.post(f"/internal/runs/{run_id}/check", json=metrics)
    assert response.status_code == 200, response.text
    return run_id, response.json()["problems"]


def _good_run(
    client: TestClient, offers: list[OfferIn], cells: CellCounts | None = None
) -> None:
    run_id, _ = _check(client, offers, cells)
    body = {"status": "OK", "items_found": len(offers), "force": True}
    assert client.post(f"/internal/runs/{run_id}/finish", json=body).json()["status"] == "OK"


def _without_price(offers: list[OfferIn], count: int) -> list[OfferIn]:
    for offer in offers[:count]:
        for departure in offer.departures:
            departure.prices = []
    return offers


def test_check_accepts_an_ordinary_day(client: TestClient) -> None:
    _good_run(client, _offers(range(50), price=100))
    assert _check(client, _offers(range(45), price=120))[1] == []


@pytest.mark.parametrize(
    ("offers", "problem"),
    [
        pytest.param(_offers(range(50), price=49), "prosečna cena EUR", id="pad-cene"),
        pytest.param(_offers(range(50), price=151), "prosečna cena EUR", id="rast-cene"),
        pytest.param(_offers(range(50), price=50), "prosečna cena EUR", id="cena-tacno-pola"),
        pytest.param(_offers(range(50), price=150), "prosečna cena EUR", id="cena-tacno-pola-vise"),
        pytest.param(_offers(range(50), departures=1), "termina", id="termina-tacno-pola"),
        pytest.param(_offers(range(50), departures=1)[:49], "termina", id="manje-termina"),
        pytest.param(_without_price(_offers(range(50)), 6), "bez cene", id="bez-cene"),
        pytest.param([], "termina", id="prazan-krug"),
    ],
)
def test_check_reports_a_broken_run(
    client: TestClient, offers: list[OfferIn], problem: str
) -> None:
    _good_run(client, _offers(range(50), price=100))
    _, problems = _check(client, offers)
    assert [p for p in problems if problem in p], problems


def test_first_run_has_nothing_to_compare_but_needs_prices(client: TestClient) -> None:
    assert _check(client, _offers(range(50)))[1] == []
    assert len(_check(client, _without_price(_offers(range(50)), 6))[1]) == 1


def test_offers_usually_without_price_do_not_block_every_run(client: TestClient) -> None:
    _good_run(client, _without_price(_offers(range(50)), 15))
    assert _check(client, _without_price(_offers(range(50)), 17))[1] == []


def test_suspect_run_is_not_the_next_baseline(client: TestClient) -> None:
    _good_run(client, _offers(range(50), price=100))
    run_id, problems = _check(client, _offers(range(50), price=10))
    assert problems
    body = {"status": "SUSPECT", "error_message": problems[0]}
    finish = client.post(f"/internal/runs/{run_id}/finish", json=body).json()
    assert (finish["status"], finish["items_expired"]) == ("SUSPECT", 0)
    assert _check(client, _offers(range(50), price=10))[1] == problems


def test_check_of_unknown_run_returns_404(client: TestClient) -> None:
    metrics = RunMetrics.of([]).model_dump(mode="json")
    assert client.post("/internal/runs/999999999/check", json=metrics).status_code == 404


def _cells(unread: int = 0, read: int = 50, undated: int = 0, columns: int = 10) -> CellCounts:
    return CellCounts(
        price_cells=read, unread_price_cells=unread, columns=columns, undated_columns=undated
    )


@pytest.mark.parametrize(
    ("now", "problem"),
    [
        pytest.param(_cells(), None, id="sve-procitano"),
        pytest.param(_cells(unread=5, read=45), None, id="10-posto-celija"),
        pytest.param(
            _cells(unread=6, read=44), "ćelija sa ciframa bez cene: 6 od 50", id="12-posto"
        ),
        pytest.param(_cells(undated=2, columns=8), "kolona bez termina: 2 od 10", id="kolone"),
    ],
)
def test_old_baseline_without_cells_counts_as_zero(
    client: TestClient, now: CellCounts, problem: str | None
) -> None:
    """Krug upisan pre brojanja nema `cells`; poređenje ga čita kao nulu i ne pada."""
    _good_run(client, _offers(range(50)))
    problems = _check(client, _offers(range(50)), now)[1]
    assert problems == ([f"{problem}, ranije 0%"] if problem else [])


@pytest.mark.parametrize(
    ("unread", "problem"),
    [(10, False), (19, False), (21, True)],
    ids=["isto", "malo-vise", "previse"],
)
def test_lost_cells_are_compared_with_the_last_good_run(
    client: TestClient, unread: int, problem: bool
) -> None:
    """Uobičajeno je 10 od 100 ćelija; prag je deset poena iznad toga, kao za ponude bez cene."""
    _good_run(client, _offers(range(50)), _cells(unread=10, read=90))
    problems = _check(client, _offers(range(50)), _cells(unread=unread, read=100 - unread))[1]
    expected = [f"ćelija sa ciframa bez cene: {unread} od 100, ranije 10%"] if problem else []
    assert problems == expected


def test_run_without_cells_skips_the_cell_check(client: TestClient) -> None:
    """Skreper koji još ne broji ćelije ne sme da dobije SUSPECT zbog toga."""
    _good_run(client, _offers(range(50)), _cells(unread=0, read=50))
    assert _check(client, _offers(range(50)))[1] == []

def test_start_tells_how_long_the_run_may_take(client: TestClient) -> None:
    """Skreper po ovome prekida spor sajt, a rok produzava kad izvor ima mnogo strana."""

    def started() -> tuple[int, int | None]:
        answer = client.post("/internal/runs", json={"source_slug": _SLUG}).json()
        return answer["max_run_minutes"], answer["usual_pages"]

    with psycopg.connect(DATABASE_URL or "", autocommit=True) as owner:
        owner.execute("UPDATE source SET max_run_minutes = 45 WHERE slug = %s", (_SLUG,))
        try:
            _day(client, _offers(range(50)), pages_fetched=37, failed_pages=[f"{_SITE}/pala"])
            assert started() == (45, 38)
        finally:
            owner.execute(
                "UPDATE source SET max_run_minutes = DEFAULT WHERE slug = %s", (_SLUG,)
            )
    assert started()[0] == 180


@pytest.mark.parametrize("minutes", [0, 1441])
def test_run_limit_out_of_range_is_refused(minutes: int) -> None:
    with (
        psycopg.connect(DATABASE_URL or "") as owner,
        pytest.raises(psycopg.errors.CheckViolation),
    ):
        owner.execute("UPDATE source SET max_run_minutes = %s", (minutes,))
