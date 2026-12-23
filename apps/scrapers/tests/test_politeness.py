"""Razmak i broj paralelnih zahteva po domenu važe za svaki zahtev, ne samo za stranice.

Mreža je presretnuta u transportu, dakle ispod preusmeravanja i ponovljenih pokušaja, pa se
meri ono što bi sajt stvarno video. Vreme je virtuelno: petlja preskače čekanje.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from itertools import pairwise

import httpx
import pytest

from travelscrape import cli
from travelscrape.core import contact
from travelscrape.core.fetch import HttpFetcher, RobotsDisallowedError
from travelscrape.core.settings import Settings

_MIN_DELAY = 2.0

Handler = Callable[[httpx.Request], Awaitable[httpx.Response]]


class _VirtualTimeLoop(asyncio.SelectorEventLoop):
    """Sat stoji, a kad nema posla skače na sledeći zakazan događaj umesto da se čeka.

    Pravo vreme ne ulazi u njega: razmak se računa kad se zahtev pusti, a meri u transportu, pa bi
    zastoj računara između ta dva mesta (korak Windows sata je oko 16 ms) oborio test."""

    _now = 0.0

    def time(self) -> float:
        return self._now

    def _run_once(self) -> None:
        if not self._ready and self._scheduled:
            self._now = max(self._now, self._scheduled[0]._when)
        super()._run_once()


class _Site:
    """Presretnuta mreža: pamti kada je koji zahtev stigao i koliko ih je bilo odjednom."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, float]] = []
        self.robots = "User-agent: *\nAllow: /"
        self.responses: dict[str, list[httpx.Response | Exception]] = {}
        self.duration = 0.0
        self.max_parallel = 0
        self._active = 0

    async def handle(self, _transport: object, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append((url, asyncio.get_running_loop().time()))
        self._active += 1
        self.max_parallel = max(self.max_parallel, self._active)
        try:
            await asyncio.sleep(self.duration)
        finally:
            self._active -= 1
        if queued := self.responses.get(url):
            response = queued.pop(0)
            if isinstance(response, Exception):
                raise response
            return response
        is_robots = request.url.path == "/robots.txt"
        return httpx.Response(200, text=self.robots if is_robots else "<html></html>")

    @property
    def urls(self) -> list[str]:
        return [url for url, _ in self.requests]

    @property
    def gaps(self) -> list[float]:
        times = [at for _, at in self.requests]
        return [round(b - a, 3) for a, b in pairwise(times)]


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> _Site:
    site = _Site()

    async def handle(transport: object, request: httpx.Request) -> httpx.Response:
        return await site.handle(transport, request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
    monkeypatch.setattr(contact, "PROJECT_DOMAIN_CONFIRMED", True)
    return site


def _with_fetcher(
    work: Callable[[HttpFetcher], Awaitable[object]], allowed: set[str] | None = None
) -> None:
    cfg = Settings(_env_file=None, contact_email="kontakt@kudaputujem.rs")
    assert cfg.min_request_delay_s == _MIN_DELAY

    async def main() -> None:
        async with HttpFetcher(allowed_domains=allowed, settings=cfg) as fetcher:
            await work(fetcher)

    with asyncio.Runner(loop_factory=_VirtualTimeLoop) as runner:
        runner.run(main())


def test_robots_pa_prva_stranica(site: _Site) -> None:
    _with_fetcher(lambda f: f.get("https://primer.rs/ponude"))
    assert site.urls == ["https://primer.rs/robots.txt", "https://primer.rs/ponude"]
    assert site.gaps[0] >= _MIN_DELAY


def test_zastoj_racunara_ne_menja_razmak(site: _Site, monkeypatch: pytest.MonkeyPatch) -> None:
    arrive = site.handle

    async def late_first(transport: object, request: httpx.Request) -> httpx.Response:
        if not site.requests:
            time.sleep(0.02)
        return await arrive(transport, request)

    monkeypatch.setattr(site, "handle", late_first)
    _with_fetcher(lambda f: f.get("https://primer.rs/ponude"))
    assert site.gaps[0] >= _MIN_DELAY


def test_preflight_iz_rune_pa_prva_stranica(site: _Site) -> None:
    async def work(fetcher: HttpFetcher) -> None:
        assert await fetcher.check_robots("https://primer.rs/")
        await fetcher.get("https://primer.rs/ponude")

    _with_fetcher(work)
    assert len(site.requests) == 2
    assert site.gaps[0] >= _MIN_DELAY


def test_recon_robots_sitemap_i_stranica(site: _Site) -> None:
    _with_fetcher(lambda f: cli._recon_site(f, "https://primer.rs/"))
    assert site.urls == [
        "https://primer.rs/robots.txt",
        "https://primer.rs/sitemap.xml",
        "https://primer.rs/",
    ]
    assert min(site.gaps) >= _MIN_DELAY


def test_crawl_delay_vazi_vec_za_prvu_stranicu(site: _Site) -> None:
    site.robots = "User-agent: *\nCrawl-delay: 7"
    _with_fetcher(lambda f: f.get("https://primer.rs/ponude"))
    assert site.gaps[0] >= 7


def test_preusmeravanje_je_nov_zahtev(site: _Site) -> None:
    """`www` je isti sajt, pa prelazak na njega ne preskače čekanje.

    Po RFC 9309 `robots.txt` vazi za jedan host, pa se posle preusmeravanja cita i
    `robots.txt` od `www` (nalaz C2); i taj zahtev ceka razmak.
    """
    target = "https://www.primer.rs/ponude"
    site.responses["https://primer.rs/ponude"] = [
        httpx.Response(301, headers={"Location": target})
    ]
    _with_fetcher(lambda f: f.get("https://primer.rs/ponude"))
    assert site.urls == [
        "https://primer.rs/robots.txt",
        "https://primer.rs/ponude",
        "https://www.primer.rs/robots.txt",
        target,
    ]
    assert min(site.gaps) >= _MIN_DELAY


def test_ponovljen_pokusaj_ceka_crawl_delay(site: _Site) -> None:
    site.robots = "User-agent: *\nCrawl-delay: 7"
    site.responses["https://primer.rs/ponude"] = [httpx.ConnectError("prekid")]
    _with_fetcher(lambda f: f.get("https://primer.rs/ponude"))
    assert len(site.requests) == 3
    assert min(site.gaps) >= 7


def test_razliciti_domeni_se_ne_cekaju(site: _Site) -> None:
    async def work(fetcher: HttpFetcher) -> None:
        await asyncio.gather(
            fetcher.get("https://prvi.rs/ponude"), fetcher.get("https://drugi.rs/ponude")
        )

    _with_fetcher(work)
    by_path = {
        path: [at for url, at in site.requests if url.endswith(path)]
        for path in ("/robots.txt", "/ponude")
    }
    for first, second in by_path.values():
        assert second - first < 0.5


def test_najvise_dva_zahteva_odjednom(site: _Site) -> None:
    """Spor sajt: odgovor traje duže od razmaka, pa bi bez ograničenja zahtevi narasli."""
    site.duration = 20.0  # krace od roka za ceo odgovor (30 s), duze od razmaka

    async def work(fetcher: HttpFetcher) -> None:
        await asyncio.gather(*(fetcher.get(f"https://primer.rs/{i}") for i in range(6)))

    _with_fetcher(work)
    assert site.max_parallel == 2
    assert min(site.gaps) >= _MIN_DELAY


# Nalaz C2 (ZADATAK 114): posle preusmeravanja se proverava i `robots.txt` nove adrese.


def test_preusmeravanje_na_zabranjenu_putanju_se_ne_prati(site: _Site) -> None:
    site.robots = "User-agent: *\nDisallow: /privatno/"
    site.responses["https://primer.rs/ponude"] = [
        httpx.Response(302, headers={"Location": "/privatno/1"})
    ]
    with pytest.raises(RobotsDisallowedError):
        _with_fetcher(lambda f: f.get("https://primer.rs/ponude"))
    assert "https://primer.rs/privatno/1" not in site.urls


def test_preusmeravanje_na_drugi_domen_cita_njegov_robots(site: _Site) -> None:
    site.responses["https://primer.rs/ponude"] = [
        httpx.Response(301, headers={"Location": "https://drugi.rs/ponude"})
    ]
    site.responses["https://drugi.rs/robots.txt"] = [
        httpx.Response(200, text="User-agent: *\nDisallow: /")
    ]
    with pytest.raises(RobotsDisallowedError):
        _with_fetcher(lambda f: f.get("https://primer.rs/ponude"))
    assert site.urls == [
        "https://primer.rs/robots.txt",
        "https://primer.rs/ponude",
        "https://drugi.rs/robots.txt",
    ]


# ZADATAK 118: parametri adrese (D2) i zabranjeno preusmeravanje jedne stranice (D3).


def test_parametri_su_deo_proverene_adrese(site: _Site) -> None:
    site.robots = "User-agent: *\nDisallow: *?s="
    with pytest.raises(RobotsDisallowedError):
        _with_fetcher(lambda f: f.get("https://primer.rs/", params={"s": "grcka"}))
    assert site.urls == ["https://primer.rs/robots.txt"]


def test_zabranjeno_preusmeravanje_preskace_samo_tu_stranicu(site: _Site) -> None:
    site.robots = "User-agent: *\nDisallow: /privatno/"
    site.responses["https://primer.rs/ponuda/1"] = [
        httpx.Response(302, headers={"Location": "/privatno/1"})
    ]
    pages: list[httpx.Response | None] = []

    async def work(fetcher: HttpFetcher) -> None:
        pages.append(await fetcher.get_page("https://primer.rs/ponuda/1"))
        pages.append(await fetcher.get_page("https://primer.rs/ponuda/2"))
        assert fetcher.failed_pages == ["https://primer.rs/ponuda/1"]

    _with_fetcher(work)
    assert pages[0] is None
    assert pages[1] is not None
    assert "https://primer.rs/privatno/1" not in site.urls


def test_preusmeravanje_van_spiska_domena_preskace_samo_tu_stranicu(site: _Site) -> None:
    site.responses["https://primer.rs/ponuda/1"] = [
        httpx.Response(302, headers={"Location": "https://drugi.rs/ponuda/1"})
    ]
    failed: list[str] = []

    async def work(fetcher: HttpFetcher) -> None:
        assert await fetcher.get_page("https://primer.rs/ponuda/1") is None
        failed.extend(fetcher.failed_pages)

    _with_fetcher(work, allowed={"primer.rs"})
    assert failed == ["https://primer.rs/ponuda/1"]
    assert not any("drugi.rs" in url for url in site.urls)


def test_zabrana_trazene_stranice_i_dalje_prekida_krug(site: _Site) -> None:
    site.robots = "User-agent: *\nDisallow: /privatno/"
    with pytest.raises(RobotsDisallowedError):
        _with_fetcher(lambda f: f.get_page("https://primer.rs/privatno/1"))
