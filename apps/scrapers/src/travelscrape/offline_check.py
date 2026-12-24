"""Provera adaptera nad sačuvanim stranama: šta je pročitano, a šta nije. Bez mreže i bez baze.

Adapter se pokreće ceo (`scrape`), a strane dobija iz fajlova. Uputstvo: `docs/NOVA-AGENCIJA.md`.

Izveštaj ima dva dela. **Problemi** su ono što adapter ili podaci sami pokazuju kao grešku.
**Za pogled** su pitanja na koja odgovara čovek: broj u tabeli koji nije ni u jednoj ceni može
da bude uzrast deteta, a može i cena iz kolone koju adapter ne vidi.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

import yaml  # type: ignore[import-untyped]  # paket nema tipove
from selectolax.parser import HTMLParser
from travelcore.limits import offer_problems
from travelcore.models import CellCounts, OfferIn, SurchargeIn
from travelcore.normalize.money import PriceParseError, parse_amount
from travelcore.normalize.text import normalize
from travelcore.surcharges import surcharge_warnings

from .core import cells
from .core.adapter import BaseAdapter
from .core.fetch import HttpFetcher

#: Spisak mesta iz kog nastaju migracije. Postoji samo u repou, ne i u instaliranom paketu.
GEO_SEED = Path(__file__).resolve().parents[4] / "apps/api/data/geo.yaml"

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_DATE = re.compile(r"\d{1,2}\s*[./]\s*\d{1,2}\s*[./]")
_SURCHARGE_WORDS = re.compile(r"doplat|taks|osiguranj|nije uklju|ne obuhvata", re.IGNORECASE)
#: Manji broj u ćeliji je po pravilu uzrast, broj noći ili oznaka sobe.
_SMALLEST_PRICE = Decimal(20)
_SHOWN = 20


@dataclass(frozen=True)
class SavedPage:
    text: str


class SavedPages:
    """Isto što i fetcher za adapter, ali strane uzima iz fajlova."""

    def __init__(self, pages: dict[str, str], allowed_domains: Iterable[str]) -> None:
        self._pages = pages
        self._allowed = set(allowed_domains)
        self.read: list[str] = []
        self.missing: list[str] = []
        self.unreadable: list[str] = []

    async def get(self, url: str) -> SavedPage:
        page = await self.get_page(url)
        if page is None:
            raise LookupError(f"adapter traži stranu koja nije zadata: {url}")
        return page

    def page_unreadable(self, url: str, exc: Exception) -> None:
        self.unreadable.append(f"strana nije pročitana, {url}: {exc}")

    async def get_page(self, url: str) -> SavedPage | None:
        if urlsplit(url).hostname not in self._allowed:
            raise LookupError(f"adapter traži stranu van `allowed_domains`: {url}")
        if url not in self._pages:
            self.missing.append(url)
            return None
        self.read.append(url)
        return SavedPage(self._pages[url])


@dataclass
class Report:
    offers: list[OfferIn]
    counts: CellCounts
    read: list[str]
    missing: list[str]
    unused: list[str]
    unreadable: list[str]
    log: Counter[str]
    unknown_places: Counter[str]
    places_checked: bool
    problems: list[str] = field(default_factory=list)
    to_look_at: list[str] = field(default_factory=list)


class _Collect(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: Counter[str] = Counter()

    def emit(self, record: logging.LogRecord) -> None:
        self.messages[record.getMessage()] += 1


def check(adapter: BaseAdapter, pages: dict[str, str], geo_seed: Path = GEO_SEED) -> Report:
    fetcher = SavedPages(pages, adapter.allowed_domains)
    collected = _Collect()
    logger = logging.getLogger("travelscrape")
    logger.addHandler(collected)
    try:
        with cells.counting() as counts:
            offers = asyncio.run(_scrape(adapter, fetcher))
    finally:
        logger.removeHandler(collected)

    known = _known_places(geo_seed) if geo_seed.is_file() else None
    report = Report(
        offers=offers,
        counts=counts,
        read=fetcher.read,
        missing=fetcher.missing,
        unused=sorted(pages.keys() - set(fetcher.read)),
        unreadable=fetcher.unreadable,
        log=collected.messages,
        unknown_places=Counter(
            o.destination_raw or "(bez mesta)"
            for o in offers
            if known is not None and normalize(o.destination_raw or "") not in known
        ),
        places_checked=known is not None,
    )
    report.problems = _problems(adapter, report)
    report.to_look_at = _to_look_at(report, [pages[url] for url in fetcher.read])
    return report


async def _scrape(adapter: BaseAdapter, fetcher: SavedPages) -> list[OfferIn]:
    return [offer async for offer in adapter.scrape(cast(HttpFetcher, fetcher))]


def _known_places(seed: Path) -> set[str]:
    """Imena i aliasi iz spiska. Mesta koja je vlasnik potvrdio samo u bazi ovde se ne vide."""
    known: set[str] = set()

    def add(node: dict[str, object]) -> None:
        aliases = cast(list[str], node.get("aliases") or [])
        names = [node.get("name_sr"), node.get("name_en"), *aliases]
        known.update(normalize(str(name)) for name in names if name)
        for child in cast(list[dict[str, object]], node.get("children") or []):
            add(child)

    for country in yaml.safe_load(seed.read_text(encoding="utf-8")).values():
        add(country)
    return known


def _problems(adapter: BaseAdapter, report: Report) -> list[str]:
    offers, counts = report.offers, report.counts
    problems = [f"zadata strana koju adapter nije tražio: {url}" for url in report.unused]
    problems += report.unreadable
    if not offers:
        problems.append("nijedna ponuda nije pročitana")
    if counts.unread_price_cells:
        problems.append(f"ćelija sa ciframa bez cene: {counts.unread_price_cells}")
    if counts.undated_columns:
        problems.append(f"kolona bez termina: {counts.undated_columns}")
    if any(d.prices for o in offers for d in o.departures) and not counts.price_cells:
        problems.append("adapter ne broji ćelije (core/cells.py), pa se izgubljena cena ne vidi")
    problems += [
        f"nepoznato mesto {name!r}, ponuda: {count}"
        for name, count in report.unknown_places.most_common()
    ]
    problems += [
        f"isti external_id {count} puta: {external_id}"
        for external_id, count in Counter(o.external_id for o in offers).items()
        if count > 1
    ]
    for offer in offers:
        problems += [f"{offer.external_id}: {text}" for text in _offer_problems(adapter, offer)]
    return problems


def _offer_problems(adapter: BaseAdapter, offer: OfferIn) -> Iterable[str]:
    if offer.source_slug != adapter.source_slug:
        yield f"source_slug je {offer.source_slug!r}, a adapter je {adapter.source_slug!r}"
    if urlsplit(offer.url).hostname not in adapter.allowed_domains:
        yield f"link ne vodi na sajt agencije: {offer.url}"
    if not any(d.prices for d in offer.departures):
        yield "ponuda bez ijedne cene"
    for d in offer.departures:
        if d.nights != (d.end_date - d.start_date).days:
            yield f"termin {d.start_date} do {d.end_date}, a piše {d.nights} noći"
        same = Counter(
            (p.room_code, p.slot, p.pricing_basis, p.board_type, p.child_age_from)
            for p in d.prices
        )
        for (room, slot, *_), count in same.items():
            if count > 1:
                yield f"termin {d.start_date}: {count} cene za istu sobu {room!r} ({slot.value})"
    yield from offer_problems(offer)
    yield from surcharge_warnings(offer)


def _to_look_at(report: Report, pages: list[str]) -> list[str]:
    trees = [HTMLParser(page) for page in pages]
    lines = []
    if numbers := _numbers_nowhere(trees, report.offers):
        shown = ", ".join(f"{text!r}" for text in list(numbers)[:_SHOWN])
        lines.append(f"ćelije sa brojem koji nije ni u jednoj ceni ({len(numbers)}): {shown}")
    if not any(True for _ in _surcharges(report.offers)):
        sentences = _about_surcharges(trees)
        lines += [f"strana pominje doplatu, a nijedna nije pročitana: {s!r}" for s in sentences]
    return lines


def _numbers_nowhere(trees: list[HTMLParser], offers: list[OfferIn]) -> dict[str, None]:
    """Ne oslanja se na adapter, pa vidi i kolonu, red ili tabelu koju je on preskočio bez traga."""
    known = {s.amount for s in _surcharges(offers)}
    for price in (p for o in offers for d in o.departures for p in d.prices):
        known |= {price.amount, price.original_amount}
    found: dict[str, None] = {}
    for cell in (cell for tree in trees for cell in tree.css("td, th")):
        if cell.css_first("table") is not None:
            continue
        text = " ".join(cell.text(separator=" ", strip=True).split())
        if text and not _DATE.search(text) and any(n not in known for n in _numbers(text)):
            found.setdefault(text[:80])
    return found


def _numbers(text: str) -> Iterable[Decimal]:
    for token in _NUMBER.findall(text):
        try:
            amount = parse_amount(token)
        except PriceParseError:
            continue
        if amount >= _SMALLEST_PRICE:
            yield amount


def _about_surcharges(trees: list[HTMLParser]) -> list[str]:
    found: dict[str, None] = {}
    for tree in trees:
        for node in tree.css("script, style"):
            node.decompose()
        text = tree.body.text(separator="\n", strip=True) if tree.body else ""
        for line in text.splitlines():
            if _SURCHARGE_WORDS.search(line):
                found.setdefault(" ".join(line.split())[:120])
    return list(found)[:5]


def _surcharges(offers: list[OfferIn]) -> Iterable[SurchargeIn]:
    for offer in offers:
        yield from offer.surcharges
        for departure in offer.departures:
            yield from departure.surcharges


def as_text(report: Report) -> str:
    offers = report.offers
    departures = [d for o in offers for d in o.departures]
    prices = [p for d in departures for p in d.prices]
    counts = report.counts
    lines = [
        f"Strana pročitano: {len(report.read)}; adapter je tražio još {len(report.missing)}"
        " koje nisu zadate",
        f"Ponuda: {len(offers)}, termina: {len(departures)}, cena: {len(prices)}",
        f"Ćelija sa cenom: {counts.price_cells}, nepročitanih: {counts.unread_price_cells}; "
        f"kolona sa terminom: {counts.columns}, bez termina: {counts.undated_columns}",
    ]
    if departures:
        first = min(d.start_date for d in departures)
        last = max(d.start_date for d in departures)
        lines.append(f"Polasci: od {first} do {last}")
    for currency in sorted({p.currency for p in prices}):
        amounts = [p.amount for p in prices if p.currency == currency]
        lines.append(f"Iznosi: od {min(amounts)} do {max(amounts)} {currency}")
    places = Counter(o.destination_raw or "(bez mesta)" for o in offers)
    note = "" if report.places_checked else " (nije provereno: nema apps/api/data/geo.yaml)"
    lines += _section(f"Mesta{note}", (f"{name}: {n}" for name, n in places.most_common()))
    rooms = Counter(
        f"{p.room_name or p.room_code} -> {p.room_code}, osnovnih {p.capacity_adults}, "
        f"pomoćnih {p.capacity_extra}, plativih {p.min_paying or 'ne piše'}"
        for p in prices
    )
    lines += _section("Sobe", (f"{room}: {n} cena" for room, n in rooms.most_common()))
    surcharges = Counter(
        f"{s.name}, {s.kind.value}, {s.unit.value}, "
        f"{'bez iznosa' if s.amount is None else s.amount} {s.currency or ''}, {s.payable.value}"
        for s in _surcharges(offers)
    )
    lines += _section("Doplate", (f"{text}: {n}" for text, n in surcharges.most_common()))
    lines += _section("Upozorenja adaptera", (f"{t} (x{n})" for t, n in report.log.most_common()))
    lines += _section("Za pogled", report.to_look_at)
    lines += _section("Problemi", report.problems)
    return "\n".join(lines)


def _section(title: str, rows: Iterable[str]) -> list[str]:
    items = list(rows)
    more = [f"  i još {len(items) - _SHOWN}"] if len(items) > _SHOWN else []
    return [f"{title}: {len(items) or 'nema'}", *(f"  {row}" for row in items[:_SHOWN]), *more]
