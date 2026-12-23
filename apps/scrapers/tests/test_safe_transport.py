"""Veličina odgovora i adresa veze. Mreža je presretnuta ispod httpx-a, ništa ne izlazi."""

from __future__ import annotations

import asyncio
import gzip
import socket
from collections.abc import AsyncIterator, Iterable
from typing import Any

import httpcore
import httpx
import pytest

from travelscrape.core import contact
from travelscrape.core.fetch import HttpFetcher, ResponseTooLargeError, SsrfError
from travelscrape.core.settings import Settings

_PUBLIC = "93.184.216.34"
_OTHER = "93.184.216.35"
_LIMIT = 100_000
_ROBOTS = b"HTTP/1.1 200 OK\r\nContent-Length: 25\r\n\r\nUser-agent: *\nAllow: / \n\n"
_PAGE = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"


def _fetcher() -> HttpFetcher:
    return HttpFetcher(
        allowed_domains={"primer.rs"},
        settings=Settings(
            _env_file=None,
            contact_email="kontakt@kudaputujem.rs",
            min_request_delay_s=0,
            max_response_bytes=_LIMIT,
        ),
    )


@pytest.fixture(autouse=True)
def domain_confirmed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(contact, "PROJECT_DOMAIN_CONFIRMED", True)


# --------------------------------------------------------------------------- adresa veze


class _Network:
    """DNS i TCP. `dns` je odgovor za svako sledeće pitanje; poslednji se ponavlja."""

    def __init__(self, *dns: list[str]) -> None:
        self.dns = list(dns)
        self.connected: list[str] = []
        self.tls_names: list[str | None] = []
        self.sent = b""
        self.dead: set[str] = set()

    def getaddrinfo(self, host: str, *_: Any, **__: Any) -> list[Any]:
        answer = self.dns.pop(0) if len(self.dns) > 1 else self.dns[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in answer]

    async def connect_tcp(self, _: object, host: str, *__: Any, **___: Any) -> Any:
        self.connected.append(host)
        if host in self.dead:
            raise httpcore.ConnectError("ne odgovara")
        network = self

        class Stream(httpcore.AsyncMockStream):
            async def write(self, buffer: bytes, timeout: float | None = None) -> None:
                network.sent += buffer

            async def start_tls(
                self, ssl_context: Any, server_hostname: Any = None, timeout: Any = None
            ) -> httpcore.AsyncNetworkStream:
                network.tls_names.append(server_hostname)
                return self

        return Stream([_ROBOTS, _PAGE])


def _install(monkeypatch: pytest.MonkeyPatch, network: _Network) -> _Network:
    monkeypatch.setattr(socket, "getaddrinfo", network.getaddrinfo)

    async def connect(backend: object, host: str, *args: Any, **kwargs: Any) -> Any:
        return await network.connect_tcp(backend, host, *args, **kwargs)

    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", connect)
    return network


async def test_veza_ide_na_proverenu_adresu(monkeypatch: pytest.MonkeyPatch) -> None:
    """Posle provere DNS vraća unutrašnju adresu. Ona se više ne pita."""
    network = _install(monkeypatch, _Network([_PUBLIC], ["127.0.0.1"]))
    async with _fetcher() as fetcher:
        response = await fetcher.get("https://primer.rs/ponuda")
    assert response.text == "ok"
    assert network.connected == [_PUBLIC]
    # Sertifikat i zaglavlje su i dalje za ime.
    assert network.tls_names == ["primer.rs"]
    assert b"Host: primer.rs\r\n" in network.sent


@pytest.mark.parametrize("dns", [["127.0.0.1"], [_PUBLIC, "10.0.0.5"], ["::1"], []])
async def test_unutrasnja_adresa_se_ne_otvara(
    monkeypatch: pytest.MonkeyPatch, dns: list[str]
) -> None:
    network = _install(monkeypatch, _Network(dns))
    async with _fetcher() as fetcher:
        assert fetcher._client is not None
        with pytest.raises(SsrfError):
            await fetcher._client.get("https://primer.rs/")
    assert network.connected == []


async def test_druga_adresa_kad_prva_ne_odgovara(monkeypatch: pytest.MonkeyPatch) -> None:
    network = _install(monkeypatch, _Network([_PUBLIC, _OTHER]))
    network.dead = {_PUBLIC}
    async with _fetcher() as fetcher:
        assert (await fetcher.get("https://primer.rs/ponuda")).text == "ok"
    assert network.connected == [_PUBLIC, _OTHER]


async def test_domen_van_spiska_se_ne_trazi(monkeypatch: pytest.MonkeyPatch) -> None:
    network = _install(monkeypatch, _Network([_PUBLIC]))
    async with _fetcher() as fetcher:
        assert fetcher._client is not None
        with pytest.raises(SsrfError, match="allowlist"):
            await fetcher._client.get("https://zlo.rs/")
    assert network.connected == []


async def test_proxy_iz_okruzenja_se_ne_koristi(monkeypatch: pytest.MonkeyPatch) -> None:
    """Preko proxy-ja bi ime razrešavao on, pa provera adrese ne bi važila."""
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    network = _install(monkeypatch, _Network([_PUBLIC]))
    async with _fetcher() as fetcher:
        await fetcher.get("https://primer.rs/ponuda")
    assert network.connected == [_PUBLIC]


# --------------------------------------------------------------------------- veličina odgovora


class _Body(httpx.AsyncByteStream):
    """Pamti koliko je delova pročitano i da li je veza zatvorena."""

    def __init__(self, chunks: Iterable[bytes]) -> None:
        self._chunks = chunks
        self.read = 0
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            self.read += 1
            yield chunk

    async def aclose(self) -> None:
        self.closed = True


def _answer(monkeypatch: pytest.MonkeyPatch, pages: dict[str, httpx.Response]) -> None:
    async def handle(_: object, request: httpx.Request) -> httpx.Response:
        if request.url.path in pages:
            return pages[request.url.path]
        return httpx.Response(200, text="User-agent: *\nAllow: /")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)


def _endless() -> _Body:
    return _Body(b"x" * 1000 for _ in range(1_000_000))


async def test_citanje_se_prekida_na_granici(monkeypatch: pytest.MonkeyPatch) -> None:
    body = _endless()
    _answer(monkeypatch, {"/velika": httpx.Response(200, stream=body)})
    async with _fetcher() as fetcher:
        with pytest.raises(ResponseTooLargeError):
            await fetcher.get("https://primer.rs/velika")
    assert body.read == _LIMIT // 1000 + 1
    assert body.closed


async def test_meri_se_raspakovan_odgovor(monkeypatch: pytest.MonkeyPatch) -> None:
    packed = gzip.compress(b"x" * (_LIMIT + 1))
    assert len(packed) < 1000
    page = httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=_Body([packed]))
    _answer(monkeypatch, {"/bomba": page})
    async with _fetcher() as fetcher:
        with pytest.raises(ResponseTooLargeError):
            await fetcher.get("https://primer.rs/bomba")


async def test_dvostruko_pakovan_odgovor_se_ne_otvara(monkeypatch: pytest.MonkeyPatch) -> None:
    body = _Body([gzip.compress(gzip.compress(b"x"))])
    page = httpx.Response(200, headers={"Content-Encoding": "gzip, gzip"}, stream=body)
    _answer(monkeypatch, {"/bomba": page})
    async with _fetcher() as fetcher:
        with pytest.raises(ResponseTooLargeError):
            await fetcher.get("https://primer.rs/bomba")
    assert body.read == 0


async def test_i_telo_preusmeravanja_ima_granicu(monkeypatch: pytest.MonkeyPatch) -> None:
    """httpx ga pročita celo pre nego što ode dalje."""
    body = _endless()
    moved = httpx.Response(302, headers={"Location": "/nova"}, stream=body)
    _answer(monkeypatch, {"/stara": moved})
    async with _fetcher() as fetcher:
        with pytest.raises(ResponseTooLargeError):
            await fetcher.get("https://primer.rs/stara")
    assert body.read == _LIMIT // 1000 + 1


async def test_prevelik_robots_je_zabrana(monkeypatch: pytest.MonkeyPatch) -> None:
    _answer(monkeypatch, {"/robots.txt": httpx.Response(200, stream=_endless())})
    async with _fetcher() as fetcher:
        assert await fetcher.check_robots("https://primer.rs/") is False


async def test_prevelika_stranica_se_preskace(monkeypatch: pytest.MonkeyPatch) -> None:
    """Njene ponude se ne gase, jer je adresa u spisku palih."""
    _answer(monkeypatch, {"/velika": httpx.Response(200, stream=_endless())})
    async with _fetcher() as fetcher:
        assert await fetcher.get_page("https://primer.rs/velika") is None
        assert fetcher.failed_pages == ["https://primer.rs/velika"]


async def test_odgovor_do_granice_ostaje_isti(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "šđž" * 1000
    page = httpx.Response(
        200,
        headers=[
            ("Content-Type", "text/html; charset=windows-1250"),
            ("Content-Encoding", "gzip"),
            ("Set-Cookie", "a=1"),
            ("Set-Cookie", "b=2"),
        ],
        stream=_Body([gzip.compress(text.encode("windows-1250"))]),
    )
    _answer(monkeypatch, {"/strana": page})
    async with _fetcher() as fetcher:
        response = await fetcher.get("https://primer.rs/strana")
    assert response.text == text
    assert response.headers.get_list("set-cookie") == ["a=1", "b=2"]
    assert "content-encoding" not in response.headers


# --------------------------------------------------------------------------- rok za ceo odgovor


class _SlowBody(httpx.AsyncByteStream):
    """Svaki deo stigne brzo, ali ih ima mnogo: rok po citanju nikad ne istekne."""

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for _ in range(1000):
            await asyncio.sleep(0.05)
            yield b"x"


async def test_rok_vazi_za_ceo_odgovor(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nalaz C3 (ZADATAK 114): spor sajt ne sme da drzi zahtev duze od roka."""
    _answer(monkeypatch, {"/spora": httpx.Response(200, stream=_SlowBody())})
    fetcher = HttpFetcher(
        allowed_domains={"primer.rs"},
        settings=Settings(
            _env_file=None,
            contact_email="kontakt@kudaputujem.rs",
            min_request_delay_s=0,
            request_timeout_s=0.5,
        ),
    )
    started = asyncio.get_running_loop().time()
    async with fetcher:
        assert fetcher._client is not None
        # Bez ponovljenih pokusaja iz `get`, da test meri jedan zahtev.
        with pytest.raises(httpx.ReadTimeout):
            await fetcher._client.get("https://primer.rs/spora")
    assert asyncio.get_running_loop().time() - started < 2
