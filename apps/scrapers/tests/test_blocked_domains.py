"""Devet trajno iskljucenih izvora se ne dohvata nikako (ZADATAK 125, `core/blocked.py`).

Mreza je presretnuta u transportu, a DNS u `socket.getaddrinfo`: test pada ako zahtev ka
blokiranom domenu stigne do bilo kog od njih.
"""

from __future__ import annotations

import asyncio
import re
import socket
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, ClassVar

import httpx
import pytest

from travelscrape import cli
from travelscrape.core import contact, registry
from travelscrape.core.adapter import BaseAdapter
from travelscrape.core.blocked import BLOCKED_DOMAINS, blocked_domain
from travelscrape.core.fetch import (
    BlockedDomainError,
    HttpFetcher,
    RedirectDisallowedError,
    _PublicNetwork,
)
from travelscrape.core.settings import Settings

_ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(
    "host",
    [
        *sorted(BLOCKED_DOMAINS),
        "www.bigblue.rs",
        "a.b.lasta.rs",
        "BigBlue.RS",  # veliko slovo
        "bigblue.rs.",  # tacka na kraju je isto ime
        "WWW.FIBULA.RS.",
        "bigblue.rs:443",  # port
        " balkanviator.com ",
    ],
)
def test_blokiran_domen_i_poddomen(host: str) -> None:
    assert blocked_domain(host) is not None


@pytest.mark.parametrize(
    "host",
    [
        "nebigblue.rs",  # slicno ime, ali nije poddomen
        "bigblue.rs.primer.com",
        "bigblue.rsx",
        "bigbluers",
        "atlasta.rs",
        "lasta.rs-putovanja.com",
        "soleazur.rs",
        "::1",
        "[::1]",
        "",
    ],
)
def test_slicno_ime_prolazi(host: str) -> None:
    assert blocked_domain(host) is None


def _domains(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9-]+\.(?:rs|com)\b", text))


def test_spisak_u_kodu_je_isti_kao_u_dokumentaciji() -> None:
    sources = (_ROOT / "docs" / "SOURCES.md").read_text(encoding="utf-8")
    decision = sources.split("**Odluka 16.08.2026.**", 1)[1].split("\n\n", 1)[0]
    rules = (_ROOT / "apps" / "scrapers" / "CLAUDE.md").read_text(encoding="utf-8")
    rule = rules.split("2. Trajno van opsega", 1)[1].split("\n3. ", 1)[0]
    assert _domains(decision) == set(BLOCKED_DOMAINS)
    assert _domains(rule) == set(BLOCKED_DOMAINS)
    assert len(BLOCKED_DOMAINS) == 9


def test_nijedan_adapter_nema_blokiran_domen() -> None:
    for slug in registry.list_sources():
        adapter = registry.get(slug)
        assert not [d for d in adapter.allowed_domains if blocked_domain(d)], slug


def test_registar_odbija_adapter_sa_blokiranim_domenom() -> None:
    class Blokiran(BaseAdapter):
        source_slug = "proba-blokiran"
        allowed_domains: ClassVar[set[str]] = {"primer.rs", "WWW.BigBlue.rs"}

    with pytest.raises(ValueError, match="trajno iskljucen"):
        registry.register(Blokiran)
    assert "proba-blokiran" not in registry.list_sources()


class _Network:
    """Presretnuta mreza i DNS; pamti sta je stiglo do njih."""

    def __init__(self) -> None:
        self.requests: list[str] = []
        self.resolved: list[str] = []
        self.responses: dict[str, httpx.Response] = {}

    async def handle(self, _transport: object, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        if url in self.responses:
            return self.responses[url]
        is_robots = request.url.path == "/robots.txt"
        return httpx.Response(200, text="User-agent: *\nAllow: /" if is_robots else "<html/>")

    def getaddrinfo(self, host: str, *args: object, **kwargs: object) -> list[Any]:
        self.resolved.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]


@pytest.fixture
def network(monkeypatch: pytest.MonkeyPatch) -> _Network:
    network = _Network()

    async def handle(transport: object, request: httpx.Request) -> httpx.Response:
        return await network.handle(transport, request)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
    monkeypatch.setattr(socket, "getaddrinfo", network.getaddrinfo)
    monkeypatch.setattr(contact, "PROJECT_DOMAIN_CONFIRMED", True)
    return network


def _run(work: Callable[[HttpFetcher], Awaitable[object]], allowed: set[str] | None) -> None:
    cfg = Settings(_env_file=None, contact_email="kontakt@kudaputujem.rs", min_request_delay_s=0)

    async def main() -> None:
        async with HttpFetcher(allowed_domains=allowed, settings=cfg) as fetcher:
            await work(fetcher)

    asyncio.run(main())


@pytest.mark.parametrize(
    "url",
    [
        "https://bigblue.rs/ponude",
        "https://WWW.BigBlue.RS./ponude",
        "https://bigblue.rs:8443/ponude",
        "http://polasci.lasta.rs/",
    ],
)
@pytest.mark.parametrize("allowed", [None, {"bigblue.rs", "www.bigblue.rs."}])
def test_fetcher_ne_salje_ni_robots_ni_dns(
    network: _Network, url: str, allowed: set[str] | None
) -> None:
    """Ni spisak domena izvora (ni recon bez spiska) ne moze da dozvoli blokiran domen."""
    with pytest.raises(BlockedDomainError):
        _run(lambda f: f.get(url), allowed)
    with pytest.raises(BlockedDomainError):
        _run(lambda f: f.check_robots(url), allowed)
    assert network.requests == []
    assert network.resolved == []


def test_slicno_ime_se_dohvata(network: _Network) -> None:
    _run(lambda f: f.get("https://nebigblue.rs/ponude"), None)
    assert network.requests == ["https://nebigblue.rs/robots.txt", "https://nebigblue.rs/ponude"]


@pytest.mark.parametrize("location", ["https://fibula.rs/ponuda", "https://www.Fibula.rs./x"])
def test_preusmeravanje_na_blokiran_domen_se_ne_prati(network: _Network, location: str) -> None:
    network.responses["https://primer.rs/ponuda/1"] = httpx.Response(
        302, headers={"Location": location}
    )
    with pytest.raises(RedirectDisallowedError) as raised:
        _run(lambda f: f.get("https://primer.rs/ponuda/1"), None)
    assert isinstance(raised.value.__cause__, BlockedDomainError)
    pages: list[httpx.Response | None] = []

    async def page(fetcher: HttpFetcher) -> None:
        pages.append(await fetcher.get_page("https://primer.rs/ponuda/1"))

    _run(page, None)
    assert pages == [None]
    assert not any("fibula" in url.lower() for url in network.requests)
    assert not any("fibula" in host.lower() for host in network.resolved)


def test_robots_koji_preusmerava_na_blokiran_domen_je_zabrana(network: _Network) -> None:
    network.responses["https://primer.rs/robots.txt"] = httpx.Response(
        301, headers={"Location": "https://vivatravel.rs/robots.txt"}
    )
    assert _run_value(lambda f: f.check_robots("https://primer.rs/")) is False
    assert not any("vivatravel" in url for url in network.requests)


def _run_value(work: Callable[[HttpFetcher], Awaitable[object]]) -> object:
    found: list[object] = []

    async def keep(fetcher: HttpFetcher) -> None:
        found.append(await work(fetcher))

    _run(keep, None)
    return found[0]


def test_recon_ne_dira_blokiran_sajt(network: _Network) -> None:
    with pytest.raises(BlockedDomainError):
        _run(lambda f: cli._recon_site(f, "https://deustravel.rs/"), None)
    assert network.requests == []
    assert network.resolved == []


def test_veza_se_odbija_pre_dns_a(network: _Network) -> None:
    """Poslednja brana: i zahtev koji bi zaobisao proveru iznad ne stize do DNS-a."""
    with pytest.raises(BlockedDomainError):
        asyncio.run(_PublicNetwork().connect_tcp("www.odeontravel.rs", 443))
    assert network.resolved == []
