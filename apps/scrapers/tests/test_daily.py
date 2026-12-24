"""Dnevni krug nad laznim izvorima: i sajtovi i nas API su presretnuti."""

from __future__ import annotations

import asyncio
import json
import pathlib
from collections.abc import AsyncIterator, Callable
from typing import Any, ClassVar

import httpx
import pytest
from travelcore.models import OfferIn
from typer.testing import CliRunner

from travelscrape import cli
from travelscrape.adapters.soleazur import SoleAzurAdapter
from travelscrape.core import contact, registry
from travelscrape.core.adapter import BaseAdapter
from travelscrape.core.daily import _LOCK
from travelscrape.core.fetch import HttpFetcher
from travelscrape.core.run_lock import run_lock
from travelscrape.core.settings import Settings


class _Adapter(BaseAdapter):
    async def scrape(self, fetcher: HttpFetcher) -> AsyncIterator[OfferIn]:
        for domain in sorted(self.allowed_domains):
            await fetcher.get(f"https://{domain}/{self.source_slug}")
        return
        yield


class _First(_Adapter):
    source_slug: ClassVar[str] = "lazni-prvi"
    allowed_domains: ClassVar[set[str]] = {"lazni-sajt.rs"}


class _Second(_Adapter):
    """Drugi izvor na istom sajtu."""

    source_slug: ClassVar[str] = "lazni-drugi"
    allowed_domains: ClassVar[set[str]] = {"lazni-sajt.rs"}


class _Other(_Adapter):
    """Izvor na drugom sajtu."""

    source_slug: ClassVar[str] = "lazni-treci"
    allowed_domains: ClassVar[set[str]] = {"drugi-sajt.rs"}


class _World:
    def __init__(self) -> None:
        self.sources = ["lazni-prvi", "lazni-drugi"]
        self.paused: list[dict[str, str]] = []
        self.finished: list[dict[str, Any]] = []
        self.visited: list[str] = []
        self.visited_at: list[float] = []
        self.clock: Callable[[], float] = lambda: 0.0
        self.calls: list[str] = []
        self.started: list[dict[str, Any]] = []
        self.cache: list[dict[str, bool]] = [{"enabled": True, "warm": True}]
        self.health = [{"source_slug": "lazni-prvi", "health": "OK", "problems": []}]
        self.blocked: set[str] = set()
        self.robots = "User-agent: *\nAllow: /"
        self.pages: dict[str, str] = {}
        self.checked: list[dict[str, Any]] = []
        self.api_is_starting = 0
        self.ingested: dict[str, Any] = {}

    def site(self, request: httpx.Request) -> httpx.Response:
        self.visited.append(request.url.path)
        self.visited_at.append(self.clock())
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=self.robots)
        if request.url.path in self.pages:
            html = self.pages[request.url.path].encode("utf-8")
            return httpx.Response(200, content=html, headers={"content-type": "text/html"})
        return httpx.Response(403 if request.url.path in self.blocked else 200)

    def api(self, request: httpx.Request) -> httpx.Response:
        if self.api_is_starting:
            self.api_is_starting -= 1
            raise httpx.ConnectError("API jos ne radi")
        path = request.url.path.removeprefix("/internal/")
        self.calls.append(path)
        answer: dict[str, Any] = {}
        if path == "sources":
            answer = {"source_slugs": self.sources, "paused": self.paused}
        elif path == "cache":
            answer = self.cache.pop(0) if len(self.cache) > 1 else self.cache[0]
        elif path == "health":
            assert request.method == "POST"
            answer = {"sources": self.health}
        elif path == "runs":
            self.started.append(json.loads(request.content))
            answer = {"run_id": 7}
        elif path == "runs/7/check":
            self.checked.append(json.loads(request.content))
            answer = {"problems": []}
        elif path == "ingest/offers":
            answer = self.ingested
        elif path == "runs/7/finish":
            body = json.loads(request.content)
            self.finished.append(body)
            answer = {"run_id": 7, "status": body["status"], "items_expired": 0, "message": ""}
        return httpx.Response(200, json=answer)


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> _World:
    world = _World()

    async def site(_: object, request: httpx.Request) -> httpx.Response:
        return world.site(request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", site)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda _, r: world.api(r))
    monkeypatch.setattr(contact, "PROJECT_DOMAIN_CONFIRMED", True)
    monkeypatch.setattr(
        registry, "_registry", {"lazni-prvi": _First, "lazni-drugi": _Second, "lazni-treci": _Other}
    )
    return world


def _daily(
    monkeypatch: pytest.MonkeyPatch, *, delay: float = 0, contact: str | None = "bot@nas-domen.rs"
) -> tuple[int, str]:
    cfg = Settings(
        _env_file=None,
        contact_email=contact,
        min_request_delay_s=delay,
        api_retry_wait_s=0,
        cache_warm_poll_s=0.01,
        cache_warm_timeout_s=0.2,
    )
    monkeypatch.setattr(cli, "settings", cfg)
    result = CliRunner().invoke(cli.app, ["daily"])
    return result.exit_code, result.output


def test_svi_izvori_redom_pa_kes_pa_uzbune(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    exit_code, output = _daily(monkeypatch)
    assert exit_code == 0, output
    assert world.visited == ["/robots.txt", "/lazni-prvi", "/robots.txt", "/lazni-drugi"]
    run = ["runs", "runs/7/check", "runs/7/finish"]
    assert world.calls == ["sources", *run, *run, "cache", "health"]
    assert [start["trigger_kind"] for start in world.started] == ["SCHEDULED"] * 2
    assert "lazni-prvi: OK" in output
    assert "zagrejan" in output


@pytest.mark.parametrize(
    ("robots", "expected"),
    [("", 2.0), ("\nCrawl-delay: 30", 30.0)],
    ids=["nas-razmak", "crawl-delay"],
)
def test_razmak_vazi_i_izmedju_dva_izvora_na_istom_sajtu(
    world: _World, monkeypatch: pytest.MonkeyPatch, robots: str, expected: float
) -> None:
    """Sat ide samo dok kod ceka, pa sporo otvaranje veze ne moze da zameni razmak."""
    now = 1000.0

    async def sleep(seconds: float) -> None:
        nonlocal now
        now += seconds

    monkeypatch.setattr(asyncio.BaseEventLoop, "time", lambda _: now)
    monkeypatch.setattr(asyncio, "sleep", sleep)
    world.clock = lambda: now
    world.robots += robots
    assert _daily(monkeypatch, delay=2)[0] == 0
    assert len(world.visited_at) == 4
    assert world.visited_at[2] - world.visited_at[1] == pytest.approx(expected)


def test_pad_jednog_izvora_ne_zaustavlja_ostale(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.sources = ["bez-adaptera", "lazni-prvi", "lazni-treci"]
    world.blocked = {"/lazni-prvi"}
    exit_code, output = _daily(monkeypatch)
    assert exit_code == 1
    assert "bez-adaptera: FAILED" in output
    assert "lazni-prvi: FAILED" in output
    assert "lazni-treci: OK" in output
    assert world.calls[-2:] == ["cache", "health"]


def test_sajt_koji_nas_odbije_ne_dobija_vise_nijedan_zahtev(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Drugi izvor na istom sajtu se ne obilazi, i pauzira se i on."""
    world.sources = ["lazni-prvi", "lazni-drugi", "lazni-treci"]
    world.blocked = {"/lazni-prvi"}
    _, output = _daily(monkeypatch)
    assert world.visited == ["/robots.txt", "/lazni-prvi", "/robots.txt", "/lazni-treci"]
    block = {"status": 403, "retry_after_s": None}
    assert [run["site_block"] for run in world.finished] == [block, block, None]
    assert "lazni-prvi: FAILED, ponuda: 0 (Sajt lazni-sajt.rs nas je odbio: 403)" in output


def test_pauziran_izvor_se_preskace(world: _World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.sources = ["lazni-treci"]
    world.paused = [{"source_slug": "lazni-prvi", "reason": "403; pauza do 21.12.2026 01:20"}]
    _, output = _daily(monkeypatch)
    assert world.visited == ["/robots.txt", "/lazni-treci"]
    assert "lazni-prvi: PRESKOCEN (403; pauza do 21.12.2026 01:20)" in output


def test_pao_krug_je_greska(world: _World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.blocked = {"/lazni-prvi"}
    assert _daily(monkeypatch)[0] == 1


def test_ceka_da_se_kes_zagreje(world: _World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.cache = [{"enabled": True, "warm": warm} for warm in (False, False, True)]
    assert _daily(monkeypatch)[0] == 0
    assert world.calls.count("cache") == 3


def test_hladan_kes_je_greska_a_uzbune_ipak_idu(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.cache = [{"enabled": True, "warm": False}]
    exit_code, output = _daily(monkeypatch)
    assert exit_code == 1
    assert "nije zagrejan" in output
    assert world.calls[-1] == "health"


def test_iskljuceno_zagrevanje_nije_greska(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.cache = [{"enabled": False, "warm": False}]
    assert _daily(monkeypatch)[0] == 0


def test_bolestan_izvor_je_greska(world: _World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.health[0] |= {"health": "FAILING", "problems": ["50 h bez dobrog kruga"]}
    exit_code, output = _daily(monkeypatch)
    assert exit_code == 1
    assert "lazni-prvi: FAILING (50 h bez dobrog kruga)" in output


def test_nijedan_ukljucen_izvor_je_greska(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.sources = []
    exit_code, output = _daily(monkeypatch)
    assert exit_code == 1
    assert "nijedan izvor nije ukljucen" in output


def test_ceka_api_koji_se_tek_pokrece(world: _World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.api_is_starting = 3
    assert _daily(monkeypatch)[0] == 0


@pytest.mark.parametrize("domain_confirmed", [False, True])
def test_na_brani_staje_i_kaze_zasto(
    world: _World, monkeypatch: pytest.MonkeyPatch, domain_confirmed: bool
) -> None:
    monkeypatch.setattr(contact, "PROJECT_DOMAIN_CONFIRMED", domain_confirmed)
    exit_code, output = _daily(monkeypatch, contact=None if domain_confirmed else "bot@domen.rs")
    assert exit_code == 1
    text = " ".join(output.split())
    assert "Živo skrepovanje je zaustavljeno" in text
    reason = "SCRAPER_CONTACT_EMAIL nije podešen" if domain_confirmed else "nije potvrđen"
    assert reason in text
    assert (world.visited, world.calls) == ([], [])


def test_dva_dnevna_kruga_ne_idu_uporedo(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    with run_lock(_LOCK):
        exit_code, output = _daily(monkeypatch)
    assert exit_code == 1
    assert "već u toku" in output
    assert (world.visited, world.calls) == ([], [])


_FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "soleazur" / "display_prices.html"
_SOLEAZUR = _FIXTURE.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("old", "new", "line", "cells"),
    [
        pytest.param(
            "<td>359€ (449€)</td>",
            "<td>359 din (449 din)</td>",
            "soleazur-grcka: OK, ponuda: 7, neprocitanih celija sa cenom: 1\n",
            {"price_cells": 12, "unread_price_cells": 1, "columns": 5, "undated_columns": 0},
            id="celija",
        ),
        pytest.param(
            "Termin boravka 07.09.-17.09.",
            "Termin boravka uskoro",
            "soleazur-grcka: OK, ponuda: 7, kolona bez termina: 1\n",
            {"price_cells": 12, "unread_price_cells": 0, "columns": 4, "undated_columns": 1},
            id="kolona",
        ),
        pytest.param(
            "<td>359€ (449€)</td>",
            "<td>359€ (449€)</td>",
            "soleazur-grcka: OK, ponuda: 7\n",
            {"price_cells": 13, "unread_price_cells": 0, "columns": 5, "undated_columns": 0},
            id="ispravna",
        ),
    ],
)
def test_pokvarena_celija_stize_do_reda_u_zbiru(
    world: _World,
    monkeypatch: pytest.MonkeyPatch,
    old: str,
    new: str,
    line: str,
    cells: dict[str, int],
) -> None:
    """Pravi adapter nad pokvarenim fixture-om: broj ide u proveru kruga i u dnevni zbir."""
    assert _SOLEAZUR.count(old) == 1
    world.pages["/lm/display_prices.php"] = _SOLEAZUR.replace(old, new)
    world.sources = ["soleazur-grcka"]
    monkeypatch.setitem(registry._registry, "soleazur-grcka", SoleAzurAdapter)
    exit_code, output = _daily(monkeypatch)
    assert exit_code == 0, output
    assert [check["cells"] for check in world.checked] == [cells]
    assert f"krug    {line}" in output


def test_upozorenja_sa_upisa_stizu_do_reda_u_zbiru(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.pages["/lm/display_prices.php"] = _SOLEAZUR
    world.sources = ["soleazur-grcka"]
    world.ingested = {"warnings": ["1: prvo", "2: drugo", "3: treće"], "warning_count": 3}
    monkeypatch.setitem(registry._registry, "soleazur-grcka", SoleAzurAdapter)
    exit_code, output = _daily(monkeypatch)
    assert exit_code == 0, output
    assert "soleazur-grcka: OK, ponuda: 7, upozorenja: 3 (1: prvo; 2: drugo)\n" in output
