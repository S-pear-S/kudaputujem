"""Siguran HTTP klijent sa SSRF zastitom i rate limitom.

Sve HTTP komunikacije sa scraped sajtovima idu kroz ovaj modul.
Adapteri NE smeju koristiti httpx direktno.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import math
import socket
from collections.abc import AsyncGenerator, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpcore
import httpx
from protego import Protego
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)
from travelcore.enums import RobotsVerdict
from travelcore.models import SiteBlock

from .blocked import blocked_domain
from .contact import require_contact
from .settings import Settings
from .settings import settings as default_settings

log = logging.getLogger(__name__)

DEFAULT_CONTACT = "kontakt@kudaputujem.rs"


def build_user_agent(contact: str) -> str:
    return f"KudaPutujemBot/0.1 (+https://kudaputujem.rs/bot; {contact})"


USER_AGENT = build_user_agent(DEFAULT_CONTACT)


# ---------------------------------------------------------------------------
# Greske
# ---------------------------------------------------------------------------


class FetchError(RuntimeError):
    """Bazna klasa za greske fetchera."""


class SsrfError(FetchError):
    """URL je odbijen zbog SSRF zastite."""


class BlockedDomainError(SsrfError):
    """Host je jedan od trajno iskljucenih izvora ili njegov poddomen (`core/blocked.py`)."""


class RobotsDisallowedError(FetchError):
    """robots.txt zabranjuje scrapovanje ovog URL-a."""


class RobotsUnavailableError(RobotsDisallowedError):
    """`robots.txt` nije procitan, pa se sajt ne obilazi. Isto kao zabrana (fail-closed), ali
    uzrok je sajt koji ne odgovara, i poruka to kaze."""


class RedirectDisallowedError(RobotsDisallowedError):
    """Trazena adresa je dozvoljena, ali preusmerava na zabranjenu (robots ili domen van spiska).

    Zabranjena adresa se ne trazi. `get_page` takvu stranicu broji kao palu i ide dalje (nalaz D3),
    a za ostale pozivaoce je to i dalje zabrana po `robots.txt`-u.
    """


class SiteDownError(FetchError):
    """Previše stranica zaredom je palo."""


class RunTooLongError(FetchError):
    """Citanje sajta traje duze od najduzeg dozvoljenog kruga tog izvora."""


class ResponseTooLargeError(FetchError):
    """Odgovor je veci od `max_response_bytes`."""


class SiteBlockedError(FetchError):
    """Sajt nas je odbio. Posle toga mu se ne salje vise nijedan zahtev, ni u sledecem krugu
    istog procesa; koliko dugo izvor stoji odlucuje API."""

    def __init__(self, host: str, block: SiteBlock) -> None:
        wait = "" if block.retry_after_s is None else f", Retry-After {block.retry_after_s} s"
        super().__init__(f"Sajt {host} nas je odbio: {block.status}{wait}")
        self.block = block


def _site_block(response: httpx.Response) -> SiteBlock | None:
    header = response.headers.get("Retry-After")
    if response.status_code not in (403, 429) and not (header and response.is_error):
        return None
    return SiteBlock(status=response.status_code, retry_after_s=_retry_after(header))


def _retry_after(header: str | None) -> int | None:
    """Broj sekundi ili datum (RFC 9110, 10.2.3). Necitljivo je isto kao da ga nema."""
    if header is None:
        return None
    if header.isascii() and header.isdigit():
        return int(header[:9])
    try:
        until = parsedate_to_datetime(header)
    except ValueError:
        return None
    if until.tzinfo is None:
        until = until.replace(tzinfo=UTC)
    return max(0, math.ceil((until - datetime.now(UTC)).total_seconds()))


# ---------------------------------------------------------------------------
# Rate limiter po domenu
# ---------------------------------------------------------------------------


@dataclass
class DomainPace:
    """Razmak za jedan domen. Vazi i za sledeci krug istog procesa: dva izvora mogu da dele sajt."""

    min_delay: float
    last_start: float | None = None
    blocked: SiteBlockedError | None = None


class _DomainLimiter:
    """Najmanji razmak izmedju pocetaka zahteva i najveci broj paralelnih, po domenu."""

    def __init__(self, pace: DomainPace, max_concurrent: int) -> None:
        self._pace = pace
        self._sem = asyncio.Semaphore(max_concurrent)
        self._lock = asyncio.Lock()

    def raise_min_delay(self, seconds: float) -> None:
        """Podize minimalni zastoj, nikad ga ne snizava.

        `Crawl-delay` iz `robots.txt` ima prednost nad nasim minimumom kad je veci
        (nalaz S1: nikad se nije citao). Sajt koji trazi manje od naseg minimuma
        ne dobija brzi crawl — pravilo 7 u `CLAUDE.md` postavlja 2000 ms kao pod,
        ne kao cilj.
        """
        if seconds > self._pace.min_delay:
            log.info(
                "robots.txt trazi Crawl-delay %.1fs, podizem sa %.1fs",
                seconds,
                self._pace.min_delay,
            )
            self._pace.min_delay = seconds

    @asynccontextmanager
    async def slot(self) -> AsyncGenerator[None, None]:
        """Jedno od mesta za paralelne zahteve, do kraja odgovora."""
        async with self._sem:
            yield

    async def wait_turn(self) -> None:
        """Ceka da od pocetka prethodnog zahteva prodje razmak."""
        pace = self._pace
        # Sat petlje je `time.monotonic`, pa vreme vazi i u petlji sledeceg kruga.
        loop = asyncio.get_running_loop()
        async with self._lock:
            # Petlja, jer `Crawl-delay` moze da se procita i podigne razmak tokom cekanja.
            while pace.last_start is not None:
                wait = pace.last_start + pace.min_delay - loop.time()
                if wait <= 0:
                    break
                await asyncio.sleep(wait)
            pace.last_start = loop.time()


# ---------------------------------------------------------------------------
# Robots.txt kesh
# ---------------------------------------------------------------------------


class _RobotsCache:
    """Kes `robots.txt` po domenu, fail-closed.

    Nalaz S1 (`instrukcije/noveodluke.md`): stara verzija je upisivala `None` u kes
    kad dohvatanje ne uspe i vracala `True`, status odgovora nije proveravala, i
    `crawl_delay` nikad nije citala. Sve tri stvari su sada obrnute.

    **Standard se postuje tamo gde govori, politika stoji u podatku.** Po RFC 9309
    je 4xx "unavailable" i znaci da skreper **sme** da pristupi, a 5xx je
    "unreachable" i znaci potpunu zabranu. Zato 404 ovde daje
    `ALLOW_NO_ROBOTS`, a ne zabranu: fail-closed na 404 ne cuva nicju izrazenu
    zelju, jer izrazene zelje nema, a kupuje gubitak izvora.

    Stroga odluka nije ukinuta, nego **premestena na mesto gde nosi tezinu**:
    dozvola po `robots.txt`-u nije ukljucenje izvora. Uslovi koriscenja su druga i
    pravno teza provera (`tos_verdict`), i izvor bez razresenih uslova ne radi bez
    obzira na to sta `robots.txt` kaze.

    Fail-closed ostaje za: 5xx, timeout, mreznu gresku, i `robots.txt` koji se
    procita pa zabrani.
    """

    def __init__(self) -> None:
        # Vrednost je parser (robots.txt postoji) ili ALLOW_NO_ROBOTS (404).
        # Sentinel je upisan izricito, a ne kao `None`, da se ne bi citao kao
        # "nesto je poslo naopako" — tacno ta dvosmislenost je bila nalaz S1.
        # 5xx, timeout i mrezna greska se NE kesiraju, jer su prolazni: jedan
        # mrezni problem ne sme da ugasi izvor do kraja procesa.
        self._cache: dict[str, Protego | RobotsVerdict] = {}
        self._texts: dict[str, str] = {}
        # Zasto poslednje citanje nije uspelo; prazno kad je `robots.txt` procitan.
        self._unread: dict[str, str] = {}

    @staticmethod
    def _base(url: str) -> str:
        parsed = httpx.URL(url)
        return f"{parsed.scheme}://{parsed.host}"

    async def verdict(self, url: str, client: httpx.AsyncClient) -> RobotsVerdict:
        """Ishod provere za TACNU putanju iz `url`, ne za koren domena."""
        base = self._base(url)
        entry = self._cache.get(base)

        if entry is None:
            loaded = await self._load(base, client)
            if loaded is RobotsVerdict.DENY:
                return RobotsVerdict.DENY
            self._cache[base] = loaded
            entry = loaded

        if entry is RobotsVerdict.ALLOW_NO_ROBOTS:
            return RobotsVerdict.ALLOW_NO_ROBOTS

        assert isinstance(entry, Protego)
        # `can_fetch` prima pun URL, pa se proverava putanja koja se stvarno
        # dohvata — ne koren domena (bivsi preflight je proveravao samo `/`).
        if entry.can_fetch(url, USER_AGENT):
            return RobotsVerdict.ALLOW_EXPLICIT
        return RobotsVerdict.DENY

    async def is_allowed(self, url: str, client: httpx.AsyncClient) -> bool:
        """True ako se sa dobijenim ishodom sme poslati zahtev."""
        return (await self.verdict(url, client)).allows_fetch

    def crawl_delay(self, url: str) -> float | None:
        """`Crawl-delay` koji sajt trazi, ili `None` ako ga ne navodi.

        Vraca `None` i kad `robots.txt` nije (jos) procitan ili ne postoji —
        pozivalac tada ostaje na podrazumevanom minimumu iz podesavanja.
        """
        entry = self._cache.get(self._base(url))
        if not isinstance(entry, Protego):
            return None
        delay = entry.crawl_delay(USER_AGENT)
        return None if delay is None else float(delay)

    def text(self, url: str) -> str | None:
        """Vec procitan `robots.txt`, ili `None` ako ne postoji ili nije dohvacen."""
        return self._texts.get(self._base(url))

    def why_unread(self, url: str) -> str | None:
        """Razlog zbog koga `robots.txt` nije procitan, ili `None` kad jeste."""
        return self._unread.get(self._base(url))

    async def _load(
        self, base: str, client: httpx.AsyncClient
    ) -> Protego | RobotsVerdict:
        """Dohvata `robots.txt`. `DENY` znaci "ne smemo i ne kesiraj"."""
        robots_url = f"{base}/robots.txt"
        self._unread.pop(base, None)
        try:
            resp = await client.get(robots_url, follow_redirects=True)
        except Exception as exc:
            log.warning(
                "robots.txt nedostupan za %s (%s) — izvor se preskace (fail-closed)", base, exc
            )
            no_answer = isinstance(exc, httpx.TransportError)
            self._unread[base] = "nema odgovora" if no_answer else type(exc).__name__
            return RobotsVerdict.DENY

        # 404 je odgovor, ne neuspeh: sajt nije izrazio zelju. Telo se NE parsira
        # (stranica greske je cesto HTML koji citac tiho procita kao
        # "nema pravila"), ali ishod je dozvola po standardu.
        if resp.status_code == httpx.codes.NOT_FOUND:
            log.info("robots.txt ne postoji na %s (404) — ALLOW_NO_ROBOTS", base)
            return RobotsVerdict.ALLOW_NO_ROBOTS

        if resp.status_code != httpx.codes.OK:
            log.warning(
                "robots.txt za %s vratio %s — izvor se preskace (fail-closed)",
                base,
                resp.status_code,
            )
            self._unread[base] = f"status {resp.status_code}"
            return RobotsVerdict.DENY

        # Citac po RFC 9309 (nalaz C1): `urllib.robotparser` ne zna `*` i `$` i
        # primenjuje prvo pravilo umesto najduzeg, pa su zabrane tipa `/*.asmx` prolazile.
        # BOM na pocetku (fajl sacuvan kao UTF-8 sa potpisom) bi bio deo prvog reda, pa citac ne bi
        # prepoznao prvi `User-agent` i sve bi dozvolio (nalaz D1).
        text = resp.text.removeprefix("\ufeff")
        parser = Protego.parse(text)
        self._texts[base] = text
        log.debug("robots.txt ucitan: %s", robots_url)
        return parser


# ---------------------------------------------------------------------------
# SSRF zastita
# ---------------------------------------------------------------------------

_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _is_forbidden_ip(ip_str: str) -> bool:
    """True za svaku adresu koja nije na javnom internetu."""
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if isinstance(addr, ipaddress.IPv6Address):
        # IPv6 oblici koji u sebi nose IPv4 vode na tu IPv4 adresu.
        inner = addr.ipv4_mapped or addr.sixtofour
        if addr in _NAT64:
            inner = ipaddress.IPv4Address(addr.packed[12:])
        if inner is not None:
            return _is_forbidden_ip(str(inner))
    # `is_private` ne obuhvata sve: 100.64.0.0/10 nije ni privatna ni javna.
    return not addr.is_global or addr.is_multicast


def _refuse_blocked(host: str) -> None:
    """Trajno iskljucen izvor se ne dohvata ni kad nema spiska domena (recon)."""
    if domain := blocked_domain(host):
        raise BlockedDomainError(f"{host!r} je trajno iskljucen izvor ({domain})")


def _check_domain(host: str, allowed_domains: set[str] | None) -> None:
    """Baca SsrfError ako je host trajno iskljucen ili izvan allowliste."""
    _refuse_blocked(host)
    if allowed_domains is not None and host not in allowed_domains:
        raise SsrfError(
            f"Domen {host!r} nije u allowlistu za ovaj izvor. "
            f"Dozvoljeni: {sorted(allowed_domains)}"
        )


def _public_addresses(host: str) -> list[str]:
    """Adrese na koje sme da se poveze. Baca SsrfError ako je ijedna u zabranjenom opsegu."""
    addresses: list[str] = []
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise SsrfError(f"Ne mogu razresiti {host!r}: {exc}") from exc
    for info in infos:
        ip = info[4][0]
        # `getaddrinfo` vraca tuple[int, bytes] za egzoticne adresne familije
        # (npr. AF_PACKET) — za DNS/IP razresavanje ovde se to nikad ne desava,
        # ali ako se ikad desi, tretiramo isto kao neparsiranu adresu: zabrani.
        if not isinstance(ip, str) or _is_forbidden_ip(ip):
            raise SsrfError(
                f"IP {ip!r} za {host!r} je u zabranjenom opsegu (SSRF zastita)"
            )
        if ip not in addresses:  # ista adresa dodje po jednom za svaku vrstu uticnice
            addresses.append(ip)
    if not addresses:
        raise SsrfError(f"{host!r} nema nijednu adresu")
    return addresses


class _PublicNetwork(httpcore.AsyncNetworkBackend):
    """Povezuje se bas na adresu koja je proverena.

    Da se ime proverava odvojeno od veze, DNS bi izmedju ta dva koraka mogao da vrati
    unutrasnju adresu. TLS i dalje proverava sertifikat za ime, ne za adresu.
    """

    def __init__(self) -> None:
        self._network = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        _refuse_blocked(host)  # i ovde, pre DNS-a, ako zahtev ikad zaobidje proveru iznad
        *others, last = await asyncio.to_thread(_public_addresses, host)
        for address in others:
            try:
                return await self._network.connect_tcp(
                    address, port, timeout, local_address, socket_options
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                log.debug("Adresa %s za %s ne odgovara: %r", address, host, exc)
        return await self._network.connect_tcp(last, port, timeout, local_address, socket_options)

    async def sleep(self, seconds: float) -> None:
        await self._network.sleep(seconds)


class _SafeTransport(httpx.AsyncHTTPTransport):
    """Kroz njega prolazi svaki odgovor: stranice, `robots.txt` i tela preusmeravanja."""

    def __init__(self, max_bytes: int, deadline_s: float) -> None:
        super().__init__()
        # httpx ovo ne nudi kao parametar. Da i dalje vazi posle nove verzije, cuva
        # test_veza_ide_na_proverenu_adresu.
        self._pool._network_backend = _PublicNetwork()
        self._max_bytes = max_bytes
        self._deadline_s = deadline_s

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        # Rok httpx-a vazi za svako citanje posebno, pa sajt koji salje po malo drzi zahtev
        # koliko hoce. Ovaj rok vazi za ceo odgovor, od slanja do poslednjeg bajta (nalaz C3).
        try:
            async with asyncio.timeout(self._deadline_s):
                return await self._exchange(request)
        except TimeoutError as exc:
            message = f"Odgovor nije stigao za {self._deadline_s} s: {request.url}"
            raise httpx.ReadTimeout(message, request=request) from exc

    async def _exchange(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        try:
            body = await self._read(response, str(request.url))
        finally:
            await response.aclose()
        # Telo je vec raspakovano, pa ova zaglavlja vise ne vaze.
        packed = ("content-encoding", "content-length", "transfer-encoding")
        headers = [(k, v) for k, v in response.headers.multi_items() if k not in packed]
        return httpx.Response(
            response.status_code, headers=headers, content=body, extensions=response.extensions
        )

    async def _read(self, response: httpx.Response, url: str) -> bytes:
        # Meri se raspakovano, jer 10 KB moze da se raspakuje u 10 MB. Jedan procitan deo se
        # raspakuje ceo pre merenja, najvise oko hiljadu puta; dvostruko pakovanje bi to kvadriralo.
        if "," in response.headers.get("content-encoding", ""):
            raise ResponseTooLargeError(f"Odgovor je vise puta pakovan: {url}")
        body = bytearray()
        async for chunk in response.aiter_bytes():
            body += chunk
            if len(body) > self._max_bytes:
                raise ResponseTooLargeError(f"Odgovor je veci od {self._max_bytes} bajtova: {url}")
        return bytes(body)


# ---------------------------------------------------------------------------
# Glavni fetcher
# ---------------------------------------------------------------------------


def _site(host: str) -> str:
    return host.removeprefix("www.")  # isti sajt, obicno i isti server


class HttpFetcher:
    """Bezbedan async HTTP klijent za adaptere.

    Parametri:
        allowed_domains: Skup dozvoljenih domena za ovaj izvor.
                         None znaci "dozvoli sve" — koristi se samo za recon.
        settings: Konfiguracija; koristi se globalna instanca ako nije data.
        paces: Razmak po domenu koji se prenosi iz kruga u krug.
    """

    def __init__(
        self,
        allowed_domains: set[str] | None,
        settings: Settings | None = None,
        paces: dict[str, DomainPace] | None = None,
    ) -> None:
        self._allowed = allowed_domains
        self._cfg = settings or default_settings
        self._paces = {} if paces is None else paces
        self._limiters: dict[str, _DomainLimiter] = {}
        self._robots = _RobotsCache()
        self._client: httpx.AsyncClient | None = None
        # Puni ih samo `get_page`.
        self.pages_fetched = 0
        self.failed_pages: list[str] = []
        self._failed_in_a_row = 0
        self.blocked: SiteBlockedError | None = None

    # -- context manager -------------------------------------------------------

    async def __aenter__(self) -> HttpFetcher:
        # Brana je ovde jer svaka komanda do tudjeg sajta ide kroz fetcher, pa je ne moze
        # zaobici ni komanda koja tek bude dodata.
        contact = require_contact(self._cfg.contact_email)
        self._client = httpx.AsyncClient(
            headers={"User-Agent": build_user_agent(contact)},
            follow_redirects=True,
            timeout=self._cfg.request_timeout_s,
            # Uz svoj transport httpx ne gleda ni HTTP_PROXY iz okruzenja.
            transport=_SafeTransport(self._cfg.max_response_bytes, self._cfg.request_timeout_s),
            event_hooks={"request": [self._on_request], "response": [self._on_response]},
        )
        return self

    async def __aexit__(self, *args: object) -> None:
        if self._client:
            await self._client.aclose()

    # -- javni API -------------------------------------------------------------

    async def get(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """GET sa rate limitom, SSRF zastitom i OBAVEZNOM robots.txt proverom.

        Provera je obaveza fetchera, ne opcija pozivaoca (nalaz S1), pa se ne moze
        iskljuciti. Za sadrzaj samog `robots.txt`-a postoji `robots_text`.
        """
        client = self._client
        assert client is not None, "HttpFetcher mora biti korisćen kao context manager"

        # Preusmeravanje se prati ovde, korak po korak, a ne u httpx-u: svaka nova adresa
        # prolazi istu proveru `robots.txt`-a kao prva (nalaz C2), i domena u `_on_request`.
        # Parametri su deo adrese koja se proverava, i salje se bas ta adresa (nalaz D2): inace
        # `Disallow: *?s=` ne bi vazilo za `get(url, params={"s": ...})`.
        current = str(httpx.URL(url).copy_merge_params(params)) if params else url
        for hop in range(client.max_redirects + 1):
            try:
                if hop:
                    _check_domain(httpx.URL(current).host, self._allowed)
                limiter = await self._allowed_by_robots(current)
            except (RobotsDisallowedError, SsrfError) as exc:
                if not hop:
                    raise
                message = f"{url} preusmerava na zabranjenu adresu {current}"
                raise RedirectDisallowedError(message) from exc
            async with limiter.slot():
                resp = await self._do_get(current, headers=headers)
            if resp.next_request is None:
                resp.raise_for_status()
                return resp
            current = str(resp.next_request.url)
        raise httpx.TooManyRedirects(f"Previse preusmeravanja: {url}", request=resp.request)

    async def _allowed_by_robots(self, url: str) -> _DomainLimiter:
        """Digne gresku ako `robots.txt` zabranjuje `url`; vraca ogranicenje njegovog domena."""
        if not await self.check_robots(url):
            if self.blocked:  # `robots.txt` je prvi zahtev, pa odbijanje cesto stigne bas na njemu
                raise self.blocked
            raise self.robots_refusal(url)
        limiter = self._get_limiter(httpx.URL(url).host)
        # `Crawl-delay` sajta ima prednost nad nasim minimumom kad je veci.
        # Cita se posle `is_allowed`, jer je tek tada `robots.txt` u kesu.
        requested = self._robots.crawl_delay(url)
        if requested is not None:
            limiter.raise_min_delay(requested)
        return limiter

    async def get_page(self, url: str) -> httpx.Response | None:
        """Jedna od mnogo stranica sa ponudama. `None` znači da je preskočiti.

        Greška servera, prekid veze i prevelik odgovor ne obaraju krug: adresa ide u
        `failed_pages`, a API ne gasi ponude čiji je `url` u tom spisku. Zato `url`
        ponude mora da bude adresa stranice sa koje je pročitana. 404 i 410 nisu pad,
        stranica je uklonjena.

        Preusmeravanje na adresu koju `robots.txt` ili spisak domena zabranjuje je pad te
        stranice, ne celog kruga: zabranjena adresa se ne trazi.

        Sve ostalo (403, 429, `Retry-After`, `robots.txt` za trazenu adresu) je zabrana i prekida
        krug, kao i `get`.
        """
        try:
            resp = await self.get(url)
        except RedirectDisallowedError as exc:
            self._count_failed(url, exc)
            return None
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status in (httpx.codes.NOT_FOUND, httpx.codes.GONE):
                log.info("Stranica više ne postoji (%d): %s", status, url)
                self._count_answered()
                return None
            if not exc.response.is_server_error and status != httpx.codes.REQUEST_TIMEOUT:
                raise
            self._count_failed(url, exc)
            return None
        except (httpx.TransportError, ResponseTooLargeError) as exc:
            self._count_failed(url, exc)
            return None
        self._count_answered()
        return resp

    def page_unreadable(self, url: str, exc: Exception) -> None:
        """Strana je stigla, ali adapter ne ume da je procita. Racuna se kao pala: ostale strane
        idu dalje, a njene ranije ponude se ne gase."""
        log.warning("Stranica nije procitana, %s: %s", url, exc)
        self.pages_fetched -= 1
        self.failed_pages.append(url)

    async def check_robots(self, base_url: str) -> bool:
        """Vraca True ako robots.txt dozvoljava scrapovanje base_url-a. Za trajno iskljucen
        izvor dize `BlockedDomainError`, bez ijednog zahteva. Kroz ovo prolazi i svaka adresa u
        `get`, pa i svako preusmeravanje, pre prvog zahteva ka njenom sajtu."""
        assert self._client is not None
        _refuse_blocked(httpx.URL(base_url).host)
        # `robots.txt` se dohvata ovde, pa i on trosi mesto i razmak svog domena.
        async with self._get_limiter(httpx.URL(base_url).host).slot():
            return await self._robots.is_allowed(base_url, self._client)

    def delay_s(self, domains: Iterable[str]) -> float:
        """Najveci razmak izmedju zahteva za ove domene, i `Crawl-delay` iz robots.txt."""
        asked = (self._robots.crawl_delay(f"https://{domain}/") for domain in domains)
        return max(self._cfg.min_request_delay_s, *(delay or 0.0 for delay in asked), 0.0)

    def robots_refusal(self, url: str) -> RobotsDisallowedError:
        """Greska posle `check_robots` koji nije dozvolio `url`: zabrana, ili sajt ne odgovara."""
        if reason := self._robots.why_unread(url):
            host = httpx.URL(url).host
            return RobotsUnavailableError(
                f"Sajt {host} ne odgovara: robots.txt nije procitan ({reason})"
            )
        return RobotsDisallowedError(f"robots.txt zabranjuje: {url}")

    def robots_text(self, base_url: str) -> str | None:
        """Sadrzaj `robots.txt`-a posle `check_robots`; `None` ako ne postoji."""
        return self._robots.text(base_url)

    # -- interni pomocnici -----------------------------------------------------

    def _count_answered(self) -> None:
        self.pages_fetched += 1
        self._failed_in_a_row = 0

    def _count_failed(self, url: str, exc: Exception) -> None:
        log.warning("Stranica preskočena, %s: %r", url, exc)
        self.failed_pages.append(url)
        self._failed_in_a_row += 1
        if self._failed_in_a_row >= self._cfg.max_consecutive_failed_pages:
            raise SiteDownError(f"{self._failed_in_a_row} stranica zaredom je palo") from exc

    async def _on_request(self, request: httpx.Request) -> None:
        """httpx event hook — poziva se pre svakog zahteva, uklj. preusmeravanje.

        Razmak je ovde jer kroz ovu tacku prolazi sve: `robots.txt`, sitemap, stranice,
        preusmeravanja i ponovljeni pokusaji.
        """
        host = request.url.host
        _check_domain(host, self._allowed)
        await self._get_limiter(host).wait_turn()
        # Posle cekanja, jer je sajt u medjuvremenu mogao da odbije drugi zahtev.
        if blocked := self._paces[_site(host)].blocked:
            self.blocked = blocked
            raise blocked

    async def _on_response(self, response: httpx.Response) -> None:
        """Ovde prolazi svaki odgovor, pa i `robots.txt` i preusmeravanje."""
        if block := _site_block(response):
            host = response.request.url.host
            self.blocked = self._paces[_site(host)].blocked = SiteBlockedError(host, block)
            raise self.blocked

    def _get_limiter(self, host: str) -> _DomainLimiter:
        host = _site(host)
        if host not in self._limiters:
            pace = self._paces.setdefault(host, DomainPace(self._cfg.min_request_delay_s))
            self._limiters[host] = _DomainLimiter(pace, self._cfg.max_concurrent_per_domain)
        return self._limiters[host]

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        reraise=True,
    )
    async def _do_get(self, url: str, headers: dict[str, str] | None = None) -> httpx.Response:
        assert self._client is not None
        log.debug("GET %s", url)
        return await self._client.get(url, headers=headers, follow_redirects=False)
