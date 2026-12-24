"""Adapter za oktopod.rs — apartmani/hoteli u Grčkoj, cloudhosting.rs platforma.

Izvor jedne ponude: `https://www.oktopod.rs/sr/putovanje/<slug>/<id>`
Platforma:  deljeni hosting `vs<broj>.cloudhosting.rs`, generator tabela `CSSTableGenerator`
Težina:     4/5

## Struktura, potvrđena u pravom browseru 16.08.2026. (fixture iz DOM-a)

Stranica hotela ima **po jednu `<table class="CSSTableGenerator">` za svaku dužinu
boravka** (u fixture-u: 10 i 7 noći). Obe tabele su istog oblika:

```
red 0   <td colspan=N> naslov paketa — nosi tip prevoza ("...autobuski prevoz")
red 1   <td rowspan=3>Struktura</td> <td rowspan=3>Broj pomoćnih ležaja</td>
        <td rowspan=3>Broj plativih osoba</td> <td colspan=M>PERIOD BORAVKA / BROJ NOĆENJA</td>
red 2   broj noćenja po periodu (M ćelija, obično sve iste)
red 3   datumi perioda, oblik "20.05. 30.05." — dva datuma, BEZ crtice između
red 4+  struktura, pomoćni ležaji, plative osobe, pa cena po periodu (M ćelija)
```

Dve tabele na stranici NISU dva prevoza nego dve DUŽINE boravka. I dalje se grupišu
po prevozu (ne pretpostavljamo da su uvek iste) da se izbegne isti problem kao kod
soleazur adaptera: `departure` ima UNIQUE `(offer_id, start_date, end_date,
departure_place_raw)`, pa dve tabele sa istim terminom i različitim prevozom moraju
dati dva različita offer-a. U ovom fixture-u obe tabele su `BUS`.

## Ležajevi i `Broj plativih osoba`

Za `1/3+1 STD` piše jedan pomoćni ležaj i `4` plative osobe: sva četiri gosta plaćaju PUNU
cenu iz ćelije, bez popusta za pomoćni ležaj. Osnovni ležajevi se čitaju iz oznake sobe,
pomoćni iz kolone, a broj plativih osoba ide u `min_paying`: troje u toj sobi plaća četiri
mesta. Da li agencija to stvarno naplaćuje stranica ne kaže, pa se uzima skuplja varijanta
(`docs/design/kapacitet-v1.md`).

## Format cene

`170*`, `200`, `-` — broj je cena po plativoj osobi za ceo boravak. `-` znači da ta
soba u tom terminu nema ponudu. `*` iza cene znači uslovan period (fusnota na
stranici, van fixture-a) — cena se svejedno uzima, samo se beleži u `notes`.
`1/2 STD RENOV*` — tu je zvezdica deo IMENA strukture, ne cene.

## Valuta — POTVRĐENO

Cenovnik ne piše simbol valute (za razliku od soleazur `€`), ali u zaglavlju sajta
stoji kurs `1€ = 117.34 RSD` — sve cene u cenovnim tabelama su EUR. Ne konvertovati.

## Doplata za klimu

Detalj stranica ima stavku van cenovne tabele: `AC - uz doplatu na licu mesta od
6€ dnevno`. To je `SurchargeIn`, ne deo cene aranžmana: `payable=ON_SITE`,
`currency=EUR`, `amount=6`. Nema fixture sa ovim delom DOM-a još — parsira se
generičkim pretraživanjem teksta cele stranice po frazi, ne po selektoru.

## discover() ide preko sitemap-a — POTVRĐENO

`https://www.oktopod.rs/sitemap.xml` postoji: 1427 `<loc>` unosa, od kojih 1093
oblika `/sr/putovanje/<slug>/<id>` — to je ceo katalog. Broj na kraju kategorijskih
URL-ova (`/sr/grcka-apartmani/4`) je ID kategorije, ne paginacija — nema strane 2,
pa se te URL-ove ne dira. `discover()` čita sitemap i filtrira po `/sr/putovanje/`
obrascu; nema generičke ekstrakcije linkova sa listing stranica.
"""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import ClassVar

from selectolax.parser import HTMLParser, Node
from travelcore.enums import (
    BoardType,
    Payable,
    PriceSlot,
    PricingBasis,
    ProductKind,
    SurchargeCode,
    SurchargeKind,
    SurchargeUnit,
    TransportType,
)
from travelcore.models import AccommodationIn, DepartureIn, OfferIn, PriceIn, SurchargeIn
from travelcore.normalize.accommodation import accommodation_kind
from travelcore.normalize.dates import parse_date_range, possible_stay
from travelcore.normalize.money import PriceParseError, parse_amount, parse_price_cell
from travelcore.normalize.rooms import RoomCapacity, parse_room_code
from travelcore.normalize.text import slugify

from travelscrape.core import BaseAdapter, HttpFetcher, register
from travelscrape.core import cells as tally

log = logging.getLogger(__name__)

_BASE = "https://www.oktopod.rs"
_SITEMAP_URL = f"{_BASE}/sitemap.xml"
_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.IGNORECASE)
_DETAIL_PATH_RE = re.compile(r"/sr/putovanje/[^/\"'#?]+/\d+/?$")

_ID_FROM_URL = re.compile(r"/sr/putovanje/([^/]+)/(\d+)")
_AC_SURCHARGE = re.compile(
    r"\bAC\b[^\n\d€]{0,40}?(\d+(?:[.,]\d+)?)\s*€\s*dnevno", re.IGNORECASE
)

_TRANSPORT_WORDS: tuple[tuple[str, TransportType], ...] = (
    ("avio", TransportType.PLANE),
    ("sopstven", TransportType.OWN),
    ("autobus", TransportType.BUS),
    ("bus", TransportType.BUS),
)


@dataclass(frozen=True)
class _Period:
    start_date: date
    end_date: date
    nights: int


@dataclass
class _RoomPrice:
    room_raw: str
    room_code: str
    capacity_adults: int
    capacity_extra: int
    min_paying: int
    amount: Decimal
    conditional: bool


# ---------------------------------------------------------------------------
# Naslov i identitet objekta
# ---------------------------------------------------------------------------


def _cell_text(node: Node) -> str:
    return " ".join(node.text(separator=" ", strip=True).split())


def _parse_title(html_title: str) -> tuple[str, str | None] | None:
    """`VILA PENNY / HANIOTI — Oktopod Travel` -> `("VILA PENNY", "HANIOTI")`.

    Bez kose crte je sve ime. Ponuda se tada upisuje bez mesta, uz upozorenje pri upisu."""
    head = html_title.split("—")[0].split("-")[0] if "—" in html_title else html_title
    name, _, destination = head.partition("/")
    return (name.strip(), destination.strip() or None) if name.strip() else None


def _external_id_from_url(url: str) -> str | None:
    match = _ID_FROM_URL.search(url)
    return match.group(2) if match else None


def _transport_from_title(text: str) -> TransportType:
    lowered = text.lower()
    for word, kind in _TRANSPORT_WORDS:
        if word in lowered:
            return kind
    # Nijedna reč prevoza nije prepoznata — na dosad viđenim stranicama je uvek
    # bio autobus, pa je to bezbednija pretpostavka od TransportType.NONE.
    return TransportType.BUS


def _extract_ac_surcharge(page_text: str) -> SurchargeIn | None:
    """`AC - uz doplatu na licu mesta od 6€ dnevno` -> doplata za klimu.

    Nema fixture sa ovim delom DOM-a, pa se traži po tekstu cele stranice
    (frazi), ne po selektoru — bezbednije nego pogađati tag/klasu bez dokaza.
    """
    match = _AC_SURCHARGE.search(page_text)
    if not match:
        return None
    try:
        amount = parse_amount(match.group(1))
    except PriceParseError:
        return None
    return SurchargeIn(
        code=SurchargeCode.OTHER,
        name="Klima uređaj (AC)",
        kind=SurchargeKind.OPTIONAL,
        unit=SurchargeUnit.PER_UNIT_PER_NIGHT,
        amount=amount,
        currency="EUR",
        payable=Payable.ON_SITE,
        raw_text=match.group(0),
    )


# ---------------------------------------------------------------------------
# Parsiranje jedne CSSTableGenerator tabele
# ---------------------------------------------------------------------------


def _parse_periods(header_row: Node, dates_row: Node, reference: date) -> list[_Period | None]:
    nights_cells = [_cell_text(c) for c in header_row.css("td, th")]
    date_cells = [_cell_text(c) for c in dates_row.css("td, th")]

    periods: list[_Period | None] = []
    # Index-based, ne zip(): broj kolona prati ceo red, pa dve liste treba da
    # budu iste dužine po konstrukciji, ali se ovako izbegava i ruff B905
    # (zip bez strict=) i strict= kwarg koji ne postoji pre Python 3.10.
    for i in range(min(len(nights_cells), len(date_cells))):
        nights_text, date_text = nights_cells[i], date_cells[i]
        date_range = parse_date_range(date_text, reference=reference)
        nights = int(nights_text) if nights_text.strip().isdigit() else -1
        if date_range is None or not possible_stay(*date_range, nights):
            log.warning(
                "%s: kolona preskočena, termin nije pročitan iz %r (noćenja %r)",
                OktopodAdapter.source_slug,
                date_text,
                nights_text,
            )
            tally.column(dated=False)
            periods.append(None)
            continue
        tally.column(dated=True)
        start, end = date_range
        periods.append(_Period(start_date=start, end_date=end, nights=nights))
    return periods


def _room_code(raw: str) -> str:
    """`1/2 STD` -> `1/2-std`, `1/2 STD RENOV*` -> `1/2-std-renov`.

    Samo brojčani razlomak NIJE dovoljan kod: `1/2 STD` i `1/2 STD RENOV*` imaju
    istu kapacitetsku oznaku ali su različiti tipovi sobe sa različitom cenom —
    da su oba svedena na `1/2`, dve `price_option` bi delile `room_code` unutar
    istog termina i tiho izgubile razliku (nema UNIQUE ograničenje da to spreči).
    """
    text = raw.strip()
    match = re.search(r"\d\s*/\s*\d(?:\s*\+\s*\d)?", text)
    if not match:
        return slugify(text, max_length=20)

    fraction = match.group(0).replace(" ", "")
    suffix = (text[: match.start()] + text[match.end() :]).rstrip("*").strip()
    suffix_slug = slugify(suffix, max_length=30) if suffix else ""
    return f"{fraction}-{suffix_slug}" if suffix_slug else fraction


def _parse_price_cell(text: str) -> tuple[Decimal, bool] | None:
    """`170*` -> (170, uslovan period). Broj koji ne ume da se pročita ide u log i u broj
    nepročitanih ćelija."""
    try:
        money = parse_price_cell(text)
    except PriceParseError as exc:
        log.warning("%s: cena nije pročitana iz %r (%s)", OktopodAdapter.source_slug, text, exc)
        tally.price_cell(read=False)
        return None
    if money is None:
        return None
    if money.currency != "EUR":
        log.warning(
            "%s: cena nije u EUR u %r (%s)", OktopodAdapter.source_slug, text, money.currency
        )
        tally.price_cell(read=False)
        return None
    tally.price_cell(read=True)
    return (money.amount, "*" in text)


def _parse_int(text: str) -> int | None:
    text = text.strip()
    if not text or text == "-":
        return 0 if text == "-" else None
    return int(text) if text.isdigit() else None


def _extra_beds(room_raw: str, label: RoomCapacity, column: int | None, payable: int) -> int:
    """Pomoćni ležajevi iz kolone. Kad se ona ne slaže sa oznakom sobe, važi samo ako je
    potvrđuje broj plativih osoba; inače se uzima manji kapacitet, uz upozorenje."""
    if column is None:
        return label.extra
    if column == label.extra or label.adults + column == payable:
        return column
    log.warning(
        "%s: %r ne odgovara koloni sa %d pomoćnih ležajeva i %d plativih osoba, "
        "uzet je manji kapacitet",
        OktopodAdapter.source_slug,
        room_raw,
        column,
        payable,
    )
    return min(column, label.extra)


def _parse_table(
    table: Node, reference: date
) -> tuple[TransportType, list[_Period | None], list[list[_RoomPrice | None]]]:
    """Vraća (prevoz, periodi, red-po-red cene) za jednu `CSSTableGenerator` tabelu."""
    rows = table.css("tr")
    if len(rows) < 4:
        return (TransportType.BUS, [], [])

    title = _cell_text(rows[0])
    transport = _transport_from_title(title)
    periods = _parse_periods(rows[2], rows[3], reference)

    room_rows: list[list[_RoomPrice | None]] = []
    for row in rows[4:]:
        cells = row.css("td, th")
        if len(cells) < 3:
            continue
        room_raw = _cell_text(cells[0])
        if not room_raw:
            tally.lost_cells(_cell_text(cell) for cell in cells[3:])
            continue
        label = parse_room_code(room_raw)
        payable = _parse_int(_cell_text(cells[2]))
        if not label.confident or not payable:
            # Kapacitet i broj plativih osoba se ne izmišljaju.
            log.warning(
                "%s: soba preskočena, oznaka %r, plativih osoba %r",
                OktopodAdapter.source_slug,
                room_raw,
                _cell_text(cells[2]),
            )
            for period, cell in zip(periods, cells[3:], strict=False):
                if period is not None and tally.has_digits(_cell_text(cell)):
                    tally.price_cell(read=False)
            continue
        extra_beds = _extra_beds(room_raw, label, _parse_int(_cell_text(cells[1])), payable)

        code = _room_code(room_raw)
        price_cells = cells[3:]

        row_prices: list[_RoomPrice | None] = []
        for index in range(len(periods)):
            # Kolona bez termina je već izbrojana; njena ćelija ne ulazi u ponudu.
            if index >= len(price_cells) or periods[index] is None:
                row_prices.append(None)
                continue
            parsed = _parse_price_cell(_cell_text(price_cells[index]))
            if parsed is None:
                row_prices.append(None)
                continue
            amount, conditional = parsed
            row_prices.append(
                _RoomPrice(
                    room_raw=room_raw,
                    room_code=code,
                    capacity_adults=label.adults,
                    capacity_extra=extra_beds,
                    min_paying=payable,
                    amount=amount,
                    conditional=conditional,
                )
            )
        room_rows.append(row_prices)

    return (transport, periods, room_rows)


# ---------------------------------------------------------------------------
# Sklapanje ponude
# ---------------------------------------------------------------------------

_TRANSPORT_SUFFIX = {
    TransportType.BUS: "bus",
    TransportType.OWN: "own",
    TransportType.PLANE: "avio",
    TransportType.TRAIN: "voz",
    TransportType.FERRY: "trajekt",
    TransportType.MINIVAN: "minibus",
}

_TRANSPORT_LABEL = {
    TransportType.BUS: "autobus",
    TransportType.OWN: "sopstveni prevoz",
    TransportType.PLANE: "avion",
    TransportType.TRAIN: "voz",
    TransportType.FERRY: "trajekt",
    TransportType.MINIVAN: "minibus",
}


def parse_hotel_page(html: str, url: str, reference: date | None = None) -> list[OfferIn]:
    """Parsira jednu `/sr/putovanje/<slug>/<id>` stranicu. Koriste je adapter i testovi.

    `reference` je datum u odnosu na koji se pogađa godina termina bez godine u
    tekstu (isto pravilo kao `normalize.dates.parse_date_range`). Adapter ga
    ostavlja na `date.today()`; testovi ga fiksiraju da fixture bude stabilan.
    """
    reference = reference or date.today()
    tree = HTMLParser(html)
    title_node = tree.css_first("title")
    parsed_title = _parse_title(_cell_text(title_node)) if title_node else None
    if parsed_title is None:
        if tree.css_first("table.CSSTableGenerator") is not None:
            raise ValueError("cenovnik bez imena objekta u naslovu")
        return []
    name, destination = parsed_title

    external_id = _external_id_from_url(url) or slugify(f"{destination or ''}-{name}")
    full_name = f"{name}, {destination}" if destination else name

    # transport -> lista (period, [_RoomPrice])
    by_transport: dict[TransportType, list[tuple[_Period, list[_RoomPrice]]]] = {}
    seen_prices: dict[TransportType, dict[tuple[date, date], list[_RoomPrice]]] = {}

    for table in tree.css("table.CSSTableGenerator"):
        transport, periods, room_rows = _parse_table(table, reference)
        for index, period in enumerate(periods):
            if period is None:
                continue
            prices = [
                cell
                for row in room_rows
                if index < len(row) and (cell := row[index]) is not None
            ]
            if not prices:
                continue
            key = (period.start_date, period.end_date)
            seen = seen_prices.setdefault(transport, {})
            if key in seen:
                # Isti termin se već pojavio za ovaj prevoz (druga tabela) — UNIQUE
                # (offer_id, start_date, end_date, departure_place_raw) bi pukao. Ne zna se po
                # čemu se tabele razlikuju, pa se cene ne spajaju, ali ne nestaju bez traga.
                if lost := [p for p in prices if p not in seen[key]]:
                    log.warning(
                        "%s: termin %s do %s je u dve tabele, cene iz druge nisu uzete: %d",
                        OktopodAdapter.source_slug,
                        *key,
                        len(lost),
                    )
                    tally.discarded(len(lost))
                continue
            seen[key] = prices
            by_transport.setdefault(transport, []).append((period, prices))

    if not by_transport:
        return []

    ac_surcharge = _extract_ac_surcharge(tree.body.text(separator=" ") if tree.body else "")
    surcharges = [ac_surcharge] if ac_surcharge else []

    offers: list[OfferIn] = []
    for transport, entries in by_transport.items():
        departures = [
            DepartureIn(
                external_id=f"{period.start_date:%Y%m%d}-{period.nights}n",
                start_date=period.start_date,
                end_date=period.end_date,
                nights=period.nights,
                transport_type=transport,
                board_type=BoardType.RO,
                prices=[
                    PriceIn(
                        room_code=p.room_code,
                        room_name=p.room_raw,
                        capacity_adults=p.capacity_adults,
                        capacity_extra=p.capacity_extra,
                        min_paying=p.min_paying,
                        slot=PriceSlot.ADULT,
                        pricing_basis=PricingBasis.PER_PERSON_PER_STAY,
                        board_type=BoardType.RO,
                        amount=p.amount,
                        currency="EUR",
                        notes=(
                            f"pomoćni ležaji: {p.capacity_extra}"
                            + (", uslovan period" if p.conditional else "")
                        ),
                    )
                    for p in prices
                ],
            )
            for period, prices in entries
        ]

        suffix = _TRANSPORT_SUFFIX.get(transport, transport.value.lower())
        offers.append(
            OfferIn(
                source_slug=OktopodAdapter.source_slug,
                external_id=f"{external_id}__{suffix}",
                product_kind=ProductKind.PACKAGE,
                title=f"{full_name} — {_TRANSPORT_LABEL.get(transport, transport.value)}",
                url=url,
                country_raw="Grčka",
                destination_raw=destination,
                transport_type=transport,
                board_type=BoardType.RO,
                currency="EUR",
                accommodation=AccommodationIn(
                    name=name,
                    kind=accommodation_kind(name),
                    destination_raw=destination,
                    external_id=slugify(name),
                ),
                departures=departures,
                surcharges=surcharges,
                raw_attributes={"cenovnik": "CSSTableGenerator"},
            )
        )

    return offers


def detail_urls_from_sitemap(xml_text: str) -> list[str]:
    """Filtrira `sitemap.xml` na `/sr/putovanje/<slug>/<id>` unose. Koriste je adapter i testovi.

    Potvrđeno 16.08.2026: 1427 `<loc>` unosa ukupno, 1093 oblika `/sr/putovanje/...` —
    to je ceo katalog, nema potrebe za dodatnom paginacijom ili listing stranicama.
    """
    seen: dict[str, None] = {}
    for match in _LOC_RE.finditer(xml_text):
        loc = match.group(1).strip()
        if _DETAIL_PATH_RE.search(loc):
            seen.setdefault(loc, None)
    return list(seen)


@register
class OktopodAdapter(BaseAdapter):
    """cloudhosting.rs multi-tenant, jedna stranica po hotelu, više dužina boravka."""

    source_slug: ClassVar[str] = "oktopod-grcka"
    allowed_domains: ClassVar[set[str]] = {"oktopod.rs", "www.oktopod.rs"}

    async def scrape(self, fetcher: HttpFetcher) -> AsyncGenerator[OfferIn, None]:
        sitemap_resp = await fetcher.get(_SITEMAP_URL)
        detail_urls = detail_urls_from_sitemap(sitemap_resp.text)

        for url in detail_urls:
            resp = await fetcher.get_page(url)
            if resp is None:
                continue
            try:
                offers = parse_hotel_page(resp.text, url)
            except ValueError as exc:
                fetcher.page_unreadable(url, exc)
                continue
            for offer in offers:
                yield offer
