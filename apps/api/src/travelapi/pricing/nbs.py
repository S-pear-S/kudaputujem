"""Zvanični srednji kurs dinara sa sajta Narodne banke Srbije.

    cd apps/api && python -m travelapi.pricing.nbs

Pokreće se jednom dnevno, uveče: lista se objavljuje radnim danom, a važi od sledećeg. Jedno
pokretanje je najviše jedan zahtev, bez ponavljanja. Kad NBS ne odgovori ili strana ne liči na
kursnu listu, ništa se ne upisuje: važi poslednji kurs iz baze, a bez njega rezervni.

Isključeno je dok vlasnik ne potvrdi uslove korišćenja (docs/design/search-v2.md, odeljak 6).
"""

from __future__ import annotations

import logging
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

import httpx
import psycopg
from travelcore.normalize.text import normalize

from .. import db
from ..config import settings
from .exchange import latest_rate
from .price_index import apply_latest_rates

log = logging.getLogger(__name__)

URL = "https://webappcenter.nbs.rs/ExchangeRateWebApp/ExchangeRate/CurrentMiddleRate"
_USER_AGENT = "kudaputujem-kurs/1.0"
_TIMEOUT_SECONDS = 20
_MAX_BYTES = 1024 * 1024

# Tekst strane je ćirilica, a poredi se posle `normalize`.
_HEADER = ["oznaka valute", "sifra valute", "naziv zemlje", "vazi za", "srednji kurs"]
_PUBLISHED = re.compile(r"formirana na dan (\d{1,2}) (\d{1,2}) (\d{4})\b")
_CURRENCY = re.compile(r"[A-Z]{3}")
_UNIT = re.compile(r"1|10|100|1000")
_RATE = re.compile(r"\d{1,6},\d{4}")

#: Veća promena od poslednjeg kursa znači grešku u čitanju, a ne promenu na tržištu.
_MAX_CHANGE = Decimal("0.10")


class RateListError(Exception):
    """Kursna lista nije preuzeta ili ne može pouzdano da se pročita."""


@dataclass(frozen=True)
class RateList:
    published: date
    #: RSD za jednu jedinicu valute.
    rates: dict[str, Decimal]


class _Page(HTMLParser):
    """Tekst strane i redovi njenih tabela."""

    def __init__(self) -> None:
        super().__init__()
        self.text: list[str] = []
        self.rows: list[list[str]] = []
        self._in_cell = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th") and self.rows:
            self.rows[-1].append("")
            self._in_cell = True

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th"):
            self._in_cell = False

    def handle_data(self, data: str) -> None:
        self.text.append(data)
        if self._in_cell:
            self.rows[-1][-1] += data


def parse(page: str) -> RateList:
    """Strogo: jedan red koji ne liči na kurs odbacuje celu listu."""
    parser = _Page()
    parser.feed(page)
    parser.close()
    rows = [[cell.strip() for cell in row] for row in parser.rows]
    if not rows or [normalize(cell) for cell in rows[0]] != _HEADER:
        raise RateListError("nema tabele sa srednjim kursom")
    day = _PUBLISHED.search(normalize(" ".join(parser.text)))
    if day is None:
        raise RateListError("nema datuma liste")
    try:
        published = date(int(day[3]), int(day[2]), int(day[1]))
    except ValueError as exc:
        raise RateListError(f"neispravan datum {day[0]!r}") from exc

    rates: dict[str, Decimal] = {}
    for row in rows[1:]:
        if len(row) != len(_HEADER):
            raise RateListError(f"red sa {len(row)} polja: {row}")
        currency, _, _, unit, text = row
        if not (_CURRENCY.fullmatch(currency) and _UNIT.fullmatch(unit) and _RATE.fullmatch(text)):
            raise RateListError(f"nečitljiv red {row}")
        rate = Decimal(text.replace(",", ".")) / Decimal(unit)
        if rate <= 0 or currency in rates:
            raise RateListError(f"nula ili dva kursa za {currency}")
        rates[currency] = rate
    if "EUR" not in rates:
        raise RateListError("nema kursa za EUR")
    return RateList(published, rates)


def download(client: httpx.Client) -> str:
    try:
        with client.stream("GET", URL) as response:
            if response.status_code != httpx.codes.OK:
                raise RateListError(f"NBS je vratio {response.status_code}")
            body = b""
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > _MAX_BYTES:
                    raise RateListError("odgovor je prevelik")
    except httpx.HTTPError as exc:
        raise RateListError(f"NBS ne odgovara ({type(exc).__name__})") from exc
    return body.decode("utf-8", errors="replace")


def save(conn: psycopg.Connection[db.Row], rates: RateList, today: date) -> None:
    if rates.published > today:
        raise RateListError(f"lista je iz budućnosti: {rates.published}")
    for currency in settings.fallback_rates_rsd:
        new, known = rates.rates.get(currency), latest_rate(conn, currency)
        if new is None or known is None:
            continue
        if abs(new - known.rsd) > known.rsd * _MAX_CHANGE:
            raise RateListError(f"{currency} je {new}, a poslednji poznat kurs je {known.rsd}")
    with conn.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO exchange_rate (rate_date, currency, rate_rsd)
            VALUES (%(date)s, %(currency)s, %(rate)s)
            ON CONFLICT (rate_date, currency) DO UPDATE SET rate_rsd = EXCLUDED.rate_rsd
            """,
            [
                {"date": rates.published, "currency": currency, "rate": rate}
                for currency, rate in rates.rates.items()
            ],
        )


def _has_list_for(day: date) -> bool:
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT 1 FROM exchange_rate WHERE rate_date = %(day)s LIMIT 1", {"day": day}
        ).fetchone()
    return row is not None


def update(client: httpx.Client, today: date) -> None:
    """Preuzima listu ako današnja već nije u bazi, pa primenjuje poslednji kurs na indeks cena."""
    if not _has_list_for(today):
        rates = parse(download(client))
        with db.transaction() as conn:
            save(conn, rates, today)
        log.info("Kursna lista od %s: %d valuta", rates.published, len(rates.rates))
    # I kad je lista već tu: prethodno pokretanje je moglo da stane pre primene.
    apply_latest_rates()


def _client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": _USER_AGENT}, timeout=_TIMEOUT_SECONDS)


def main() -> int:
    if not settings.nbs_rates_enabled:
        log.error("Preuzimanje kursa je isključeno (NBS_RATES_ENABLED). Zahtev nije poslat.")
        return 1
    today = datetime.now(ZoneInfo("Europe/Belgrade")).date()
    try:
        with _client() as client:
            update(client, today)
    except RateListError as exc:
        log.error("Kurs nije osvežen, ostaje prethodni: %s", exc)
        return 1
    finally:
        db.close_pool()
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    sys.exit(main())
