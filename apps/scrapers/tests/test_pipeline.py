"""Ceo krug skrepovanja nad presretnutom mrežom: i sajt i naš API su lažni."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from collections.abc import AsyncGenerator, Callable
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from tenacity import wait_none
from travelcore.models import OfferIn, RunSummary

from travelscrape.adapters.oktopod import OktopodAdapter, parse_hotel_page
from travelscrape.core import contact
from travelscrape.core.fetch import HttpFetcher
from travelscrape.core.pipeline import PipelineRunner
from travelscrape.core.run_lock import RunInProgressError
from travelscrape.core.settings import Settings

_PAGE = (Path(__file__).parent / "fixtures/oktopod/putovanje_vila_penny.html").read_text("utf-8")

Answer = Callable[[], httpx.Response]


def _url(number: int) -> str:
    return f"https://www.oktopod.rs/sr/putovanje/vila-penny-hanioti/{number}"


def _status(code: int) -> Answer:
    return lambda: httpx.Response(code)


def _timeout() -> httpx.Response:
    raise httpx.ReadTimeout("nema odgovora")


class _World:
    """Sajt agencije i naš API."""

    def __init__(self, pages: int = 10) -> None:
        self.pages = [_url(n) for n in range(1, pages + 1)]
        self.answers: dict[str, Answer] = {}
        self.requested: list[str] = []
        self.all_paths: list[str] = []
        self.sent: list[dict[str, Any]] = []
        self.finished: dict[str, Any] = {}
        self.checked: dict[str, Any] = {}
        self.problems: list[str] = []
        self.final_status: str | None = None
        self.batch_keys: list[str] = []
        self.ingest_extra: dict[str, Any] = {}
        self.run_extra: dict[str, Any] = {}
        self.page_takes_s = 0.0
        self.lost_answers: list[Answer] = []  # API je seriju primio, a odgovor nije stigao

    def site(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.all_paths.append(request.url.path)
        if request.url.path in self.answers:
            return self.answers[request.url.path]()
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /")
        if request.url.path == "/sitemap.xml":
            return httpx.Response(200, text="".join(f"<loc>{page}</loc>" for page in self.pages))
        self.requested.append(url)
        if url in self.answers:
            return self.answers[url]()
        return httpx.Response(200, text=_PAGE)

    def api(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path == "/internal/runs":
            return httpx.Response(200, json={"run_id": 7, **self.run_extra})
        if request.url.path == "/internal/ingest/offers":
            self.batch_keys.append(body["batch_key"])
            if self.batch_keys.count(body["batch_key"]) == 1:
                self.sent += body["offers"]
            if self.lost_answers:
                return self.lost_answers.pop(0)()
            count = len(body["offers"])
            answer = {"received": count, "created": count, **self.ingest_extra}
            return httpx.Response(200, json=answer)
        if request.url.path == "/internal/runs/7/check":
            assert not self.sent
            self.checked = body
            return httpx.Response(200, json={"problems": self.problems})
        assert request.url.path == "/internal/runs/7/finish"
        self.finished = body
        status = self.final_status or body["status"]
        return httpx.Response(
            200, json={"run_id": 7, "status": status, "items_expired": 3, "message": "poruka"}
        )

    @property
    def sent_pages(self) -> set[str]:
        return {offer["url"] for offer in self.sent}


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> _World:
    world = _World()

    async def site(_transport: object, request: httpx.Request) -> httpx.Response:
        if request.url.path not in ("/robots.txt", "/sitemap.xml"):
            await asyncio.sleep(world.page_takes_s)
        return world.site(request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", site)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda _, r: world.api(r))
    monkeypatch.setattr(contact, "PROJECT_DOMAIN_CONFIRMED", True)
    monkeypatch.setattr(HttpFetcher._do_get.retry, "wait", wait_none())  # type: ignore[attr-defined]
    return world


def _run(*, dry_run: bool = False, force: bool = False, batch_size: int = 50) -> RunSummary:
    cfg = Settings(
        _env_file=None,
        contact_email="kontakt@kudaputujem.rs",
        min_request_delay_s=0,
        api_retry_wait_s=0,
        batch_size=batch_size,
    )
    return PipelineRunner(cfg).run(OktopodAdapter(), dry_run=dry_run, force=force)


@pytest.mark.parametrize("answer", [_status(500), _status(503), _timeout])
def test_failed_page_does_not_stop_the_run(world: _World, answer: Answer) -> None:
    world.answers[_url(4)] = answer
    assert _run().status == "OK"
    assert world.sent_pages == set(world.pages) - {_url(4)}
    assert world.finished["failed_pages"] == [_url(4)]
    assert world.finished["pages_fetched"] == 9


@pytest.mark.parametrize("code", [404, 410])
def test_removed_page_is_not_a_failed_page(world: _World, code: int) -> None:
    """Sajt je rekao da stranice nema, pa njene ponude smeju da se ugase."""
    world.answers[_url(4)] = _status(code)
    assert _run().status == "OK"
    assert world.sent_pages == set(world.pages) - {_url(4)}
    assert world.finished["failed_pages"] == []


def _with_retry_after(code: int, value: str) -> Answer:
    return lambda: httpx.Response(code, headers={"Retry-After": value})


@pytest.mark.parametrize(
    ("answer", "block"),
    [
        (_status(403), {"status": 403, "retry_after_s": None}),
        (_status(429), {"status": 429, "retry_after_s": None}),
        (_with_retry_after(429, "3600"), {"status": 429, "retry_after_s": 3600}),
        (_with_retry_after(503, "120"), {"status": 503, "retry_after_s": 120}),
        (_with_retry_after(503, "uskoro"), {"status": 503, "retry_after_s": None}),
        (
            _with_retry_after(429, "Wed, 01 Jan 2020 00:00:00 GMT"),
            {"status": 429, "retry_after_s": 0},
        ),
    ],
    ids=["403", "429", "429-sekunde", "503-sekunde", "503-necitljivo", "429-prosao-datum"],
)
@pytest.mark.parametrize("path", ["/robots.txt", "/sitemap.xml", "stranica"])
def test_blocked_run_stops_at_once(
    world: _World, path: str, answer: Answer, block: dict[str, Any]
) -> None:
    """Odbijanje vazi na svakom zahtevu, i stize do API-ja, koji izvor pauzira."""
    world.answers[_url(4) if path == "stranica" else path] = answer
    assert _run().status == "FAILED"
    assert world.finished["site_block"] == block
    assert world.sent == []
    assert world.all_paths[-1] == (httpx.URL(_url(4)).path if path == "stranica" else path)


def test_retry_after_as_a_date(world: _World) -> None:
    until = datetime.now(UTC) + timedelta(hours=2)
    world.answers[_url(4)] = _with_retry_after(429, format_datetime(until, usegmt=True))
    _run()
    assert 7100 < world.finished["site_block"]["retry_after_s"] <= 7200


def test_retry_after_on_a_good_page_is_not_a_block(world: _World) -> None:
    world.answers[_url(4)] = lambda: httpx.Response(200, text=_PAGE, headers={"Retry-After": "9"})
    assert _run().status == "OK"
    assert world.finished["site_block"] is None


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (_status(500), "status 500"),
        (_status(503), "status 503"),
        (_timeout, "nema odgovora"),
        (_status(401), "status 401"),
    ],
    ids=["500", "503", "bez-odgovora", "401"],
)
def test_robots_that_is_not_read_is_not_reported_as_a_ban(
    world: _World, answer: Answer, reason: str
) -> None:
    """Krug i dalje ne cita nista, ali uzrok je sajt, a ne zabrana (ZADATAK 156)."""
    world.answers["/robots.txt"] = answer
    summary = _run()
    assert summary.status == "FAILED"
    assert set(world.all_paths) == {"/robots.txt"}
    assert not world.sent
    message = world.finished["error_message"]
    assert "ne odgovara" in message
    assert reason in message
    assert "zabranjuje" not in message
    assert "sključiti" not in message


def test_robots_ban_does_not_advise_to_contact_the_agency(world: _World) -> None:
    world.answers["/robots.txt"] = lambda: httpx.Response(200, text="User-agent: *\nDisallow: /")
    assert _run().status == "FAILED"
    assert set(world.all_paths) == {"/robots.txt"}
    message = world.finished["error_message"]
    assert "robots.txt zabranjuje" in message
    assert "Isključiti izvor" in message
    assert "agencij" not in message


def test_run_that_takes_too_long_is_cut_and_writes_nothing(world: _World) -> None:
    """Jako spor sajt je drzao krug satima, bez uzbune, i svi izvori posle njega su cekali."""
    world.page_takes_s = 0.1
    world.run_extra = {"max_run_minutes": 0.35 / 60}
    summary = _run()
    assert summary.status == "FAILED"
    assert "najduze sme da traje" in (summary.error_message or "")
    assert 0 < world.finished["pages_fetched"] < len(world.pages)
    assert not world.checked
    assert not world.sent


def test_ordinary_run_of_a_big_source_is_never_too_long(world: _World) -> None:
    """Strane puta razmak traje duze od podesenog roka: rok se produzava, inace bi velik izvor
    padao svakog dana."""
    world.page_takes_s = 0.1
    world.run_extra = {"max_run_minutes": 0.35 / 60, "usual_pages": 10}
    world.answers["/robots.txt"] = lambda: httpx.Response(
        200, text="User-agent: *\nCrawl-delay: 0.2\nAllow: /"
    )
    assert _run().status == "OK"
    assert world.sent_pages == set(world.pages)


def test_timeout_inside_the_adapter_is_not_reported_as_a_long_run(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scrape(_self: object, _fetcher: HttpFetcher) -> AsyncGenerator[OfferIn, None]:
        raise TimeoutError("nesto drugo")
        yield

    monkeypatch.setattr(OktopodAdapter, "scrape", scrape)
    assert _run().error_message == "nesto drugo"


def test_page_the_adapter_cannot_read_does_not_stop_the_run(world: _World) -> None:
    """Cenovnik bez imena objekta. Strana je pala: njene ranije ponude se ne gase."""
    page = _PAGE[: _PAGE.index("<title>")] + _PAGE[_PAGE.index("</title>") + 8 :]
    world.answers[_url(4)] = lambda: httpx.Response(200, text=page)
    assert _run().status == "OK"
    assert world.sent_pages == set(world.pages) - {_url(4)}
    assert world.finished["failed_pages"] == [_url(4)]
    assert world.finished["pages_fetched"] == 9


def test_site_that_is_down_is_not_crawled_to_the_end(world: _World) -> None:
    world.pages = [_url(n) for n in range(1, 101)]
    world.answers = {page: _status(500) for page in world.pages[5:]}
    assert _run().status == "FAILED"
    assert len(world.requested) == 5 + 10


def test_broken_run_is_not_written(world: _World) -> None:
    world.problems = ["prosečna cena EUR: 100 ranije, 10 sada"]
    summary = _run()
    assert world.sent == []
    assert world.finished["status"] == "SUSPECT"
    assert world.finished["error_message"] == "prosečna cena EUR: 100 ranije, 10 sada"
    assert summary.status == "SUSPECT"


def test_check_sees_the_whole_run(world: _World) -> None:
    world.pages = [_url(n) for n in range(1, 61)]  # više od jednog batch-a
    _run()
    offers = len(world.sent)
    assert offers > 50
    assert world.checked["offers"] == offers
    assert world.checked["offers_without_price"] == 0
    assert world.checked["departures"] == sum(len(o["departures"]) for o in world.sent)
    assert set(world.checked["average_price"]) == {"EUR"}


def test_force_writes_the_run_and_reaches_the_api(world: _World) -> None:
    world.problems = ["kraj sezone"]
    assert _run(force=True).status == "OK"
    assert world.sent
    assert world.finished["force"] is True


def test_dry_run_never_forces_the_finish(world: _World) -> None:
    """Probni krug ništa ne upisuje, pa bi sa `force` ugasio ceo katalog."""
    _run(dry_run=True, force=True)
    assert world.finished["force"] is False


def test_summary_carries_the_final_status(world: _World) -> None:
    world.final_status = "SUSPECT"
    summary = _run()
    assert (summary.status, summary.items_expired) == ("SUSPECT", 3)


def test_warnings_of_all_batches_reach_the_summary(world: _World) -> None:
    world.ingest_extra = {"warnings": ["w"] * 40, "warning_count": 60}
    summary = _run(batch_size=4)
    batches = len(world.batch_keys)
    assert batches == 3
    assert (summary.warning_count, len(summary.warnings)) == (60 * batches, 50)


def test_interrupted_run_writes_nothing_and_reports_failed_pages(world: _World) -> None:
    world.pages = [_url(n) for n in range(1, 101)]
    world.answers = {page: _status(500) for page in world.pages[80:]}
    assert _run().status == "FAILED"
    assert world.sent == []
    assert len(world.finished["failed_pages"]) == 10


def test_batch_without_an_answer_is_sent_again(world: _World) -> None:
    world.pages = [_url(n) for n in range(1, 61)]
    world.lost_answers = [_timeout, _status(502)]
    assert _run().status == "OK"
    assert world.batch_keys == ["0", "0", "0", "1"]
    assert world.sent_pages == set(world.pages)


def test_api_that_stays_down_fails_the_run(world: _World) -> None:
    world.lost_answers = [_timeout] * 10
    assert _run().status == "FAILED"
    assert world.batch_keys == ["0"] * 4


def test_rejected_batch_is_not_repeated(world: _World) -> None:
    """409: krug je zatvoren, pa ponavljanje ne pomaže."""
    world.lost_answers = [_status(409)]
    assert _run().status == "FAILED"
    assert world.batch_keys == ["0"]


_HOLD_LOCK = """
import sys, time
from travelscrape.core.run_lock import run_lock
with run_lock(sys.argv[1]):
    print("drzim", flush=True)
    time.sleep(60)
"""


def test_second_process_waits_for_the_first_to_end_or_crash(world: _World) -> None:
    other = subprocess.Popen(
        [sys.executable, "-c", _HOLD_LOCK, OktopodAdapter.source_slug],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert other.stdout is not None
        assert other.stdout.readline().strip() == "drzim"
        with pytest.raises(RunInProgressError, match="oktopod-grcka"):
            _run()
        assert world.requested == []  # ni jedan zahtev ka sajtu
    finally:
        other.kill()  # pad procesa: brava se pušta sama
        other.communicate()
    assert _run().status == "OK"


@pytest.mark.parametrize("other", [False, True], ids=["ista", "drugacija"])
def test_ponuda_dva_puta_u_krugu(
    world: _World, monkeypatch: pytest.MonkeyPatch, other: bool
) -> None:
    """Upis druge bi termine prve proglasio nestalim. Ostaje prva, a razlika je upozorenje."""

    async def scrape(_adapter: object, _fetcher: object) -> AsyncGenerator[OfferIn, None]:
        page = _PAGE.replace("<td>170*</td><td>200</td>", "<td>170*</td><td>999</td>")
        for text in (_PAGE, page if other else _PAGE):
            for offer in parse_hotel_page(text, _url(1)):
                yield offer

    monkeypatch.setattr(OktopodAdapter, "scrape", scrape)
    world.ingest_extra = {"warnings": ["iz API-ja"], "warning_count": 1}
    summary = _run()
    (offer,) = world.sent
    assert "999" not in {p["amount"] for d in offer["departures"] for p in d["prices"]}
    assert (summary.items_found, world.checked["offers"]) == (1, 1)
    expected = (
        ["1__bus: dva puta u istom krugu sa razlicitim podacima, "
         "druga nije upisana (termina: 10)"] if other else []
    )
    assert summary.warnings == [*expected, "iz API-ja"]
    assert summary.warning_count == len(summary.warnings)
