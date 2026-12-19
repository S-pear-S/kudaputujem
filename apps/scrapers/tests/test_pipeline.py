"""Ceo krug skrepovanja nad presretnutom mrežom: i sajt i naš API su lažni."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from tenacity import wait_none
from travelcore.models import RunSummary

from travelscrape.adapters.oktopod import OktopodAdapter
from travelscrape.core import contact, fetch
from travelscrape.core.fetch import HttpFetcher
from travelscrape.core.pipeline import PipelineRunner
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
        self.sent: list[dict[str, Any]] = []
        self.finished: dict[str, Any] = {}
        self.checked: dict[str, Any] = {}
        self.problems: list[str] = []
        self.final_status: str | None = None

    def site(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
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
            return httpx.Response(200, json={"run_id": 7})
        if request.url.path == "/internal/ingest/offers":
            self.sent += body["offers"]
            count = len(body["offers"])
            return httpx.Response(200, json={"received": count, "created": count})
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
        return world.site(request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", site)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda _, r: world.api(r))
    monkeypatch.setattr(fetch, "_validate_ssrf", lambda host, allowed: None)
    monkeypatch.setattr(contact, "PROJECT_DOMAIN_CONFIRMED", True)
    monkeypatch.setattr(HttpFetcher._do_get.retry, "wait", wait_none())  # type: ignore[attr-defined]
    return world


def _run(*, dry_run: bool = False, force: bool = False) -> RunSummary:
    cfg = Settings(_env_file=None, contact_email="kontakt@kudaputujem.rs", min_request_delay_s=0)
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


@pytest.mark.parametrize("code", [403, 429])
def test_blocked_run_stops_at_once(world: _World, code: int) -> None:
    world.answers[_url(4)] = _status(code)
    assert _run().status == "FAILED"
    assert world.requested[-1] == _url(4)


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


def test_interrupted_run_writes_nothing_and_reports_failed_pages(world: _World) -> None:
    world.pages = [_url(n) for n in range(1, 101)]
    world.answers = {page: _status(500) for page in world.pages[80:]}
    assert _run().status == "FAILED"
    assert world.sent == []
    assert len(world.finished["failed_pages"]) == 10
