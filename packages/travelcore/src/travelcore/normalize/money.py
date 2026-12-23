"""Parsiranje cena sa srpskih sajtova.

Zamke koje smo videli u praksi:
    "1.234,00 EUR"   srpski format: tačka = hiljade, zarez = decimala
    "1,234.00 EUR"   engleski format na istom sajtu (kad je tema uvezena)
    "od 199 €"       prefiks "od"
    "199,00€"        bez razmaka
    "24.500 din"     dinari bez decimala
    "349 - 599 EUR"  opseg; uzimamo minimum i vraćamo oba
    "Na upit"        nema cene
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

#: Simboli valuta; važe bilo gde u tekstu.
CURRENCY_SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP"}

#: Oznake valuta koje važe samo kao cela reč ("din." je reč "din" i tačka).
CURRENCY_WORDS = {
    "eur": "EUR",
    "eura": "EUR",
    "euro": "EUR",
    "evra": "EUR",
    "evro": "EUR",
    "евра": "EUR",
    "евро": "EUR",
    "еур": "EUR",  # noqa: RUF001 - cirilica namerno: oznaka sa sajtova na cirilici
    "rsd": "RSD",
    "din": "RSD",
    "dinar": "RSD",
    "dinara": "RSD",
    "dinari": "RSD",
    "рсд": "RSD",
    "дин": "RSD",
    "динар": "RSD",
    "динара": "RSD",
    "usd": "USD",
    "gbp": "GBP",
    "chf": "CHF",
    "hrk": "HRK",
    "bam": "BAM",
    "km": "BAM",
}

_CURRENCY_WORD = re.compile(
    r"(?<![^\W\d_])(" + "|".join(sorted(CURRENCY_WORDS, key=len, reverse=True)) + r")(?![^\W\d_])",
    re.IGNORECASE,
)
#: "250e" i "250 e": golo "e" je evro samo neposredno iza broja i kad iza njega nema slova.
_BARE_E = re.compile(r"(?<=\d)\s?e(?![^\W\d_])", re.IGNORECASE)

_NO_PRICE = re.compile(
    r"\b(na upit|upit|po dogovoru|nema cene|rasprodato|popunjeno|sold ?out)\b",
    re.IGNORECASE,
)

_NUMBER_RE = re.compile(r"\d[\d\s., ']*\d|\d")


@dataclass(frozen=True)
class Money:
    amount: Decimal
    currency: str

    def __str__(self) -> str:
        return f"{self.amount} {self.currency}"


class PriceParseError(ValueError):
    pass


def detect_currency(text: str, default: str = "EUR") -> str:
    """Valuta iz teksta, ili `default` kad je tekst ne navodi.

    Oznaka važi kao simbol (€, $, £) ili kao cela reč (EUR, din, KM, дин ...), nikad kao deo
    reči: "cena" i "Neto" ne nose evro. Dve različite valute ili simbol valute koji ne znamo
    (Unicode kategorija Sc, npr. ₺) dižu `PriceParseError`, jer se valuta ne pogađa.
    """
    found: set[str] = set()
    for char in text:
        if unicodedata.category(char) == "Sc":
            if char not in CURRENCY_SYMBOLS:
                raise PriceParseError(f"nepoznat simbol valute {char!r}: {text!r}")
            found.add(CURRENCY_SYMBOLS[char])
    found.update(CURRENCY_WORDS[m.group(1).lower()] for m in _CURRENCY_WORD.finditer(text))
    if _BARE_E.search(text):
        found.add("EUR")
    if len(found) > 1:
        raise PriceParseError(f"više valuta ({', '.join(sorted(found))}): {text!r}")
    return found.pop() if found else default


def parse_amount(raw: str) -> Decimal:
    """Pretvara jedan broj iz teksta u Decimal, sam pogađa separatore.

    Pravilo: poslednji separator je decimalni AKO iza njega ima tačno 1 ili 2 cifre
    I ima još separatora ispred ili je vodeći deo kraći od 4 cifre. Inače je hiljadni.
    """
    text = raw.strip().replace("\xa0", "").replace(" ", "").replace("'", "")
    if not text:
        raise PriceParseError(f"prazan broj: {raw!r}")

    last_dot = text.rfind(".")
    last_comma = text.rfind(",")

    if last_dot == -1 and last_comma == -1:
        cleaned = text
    else:
        sep_pos = max(last_dot, last_comma)
        sep = text[sep_pos]
        decimals = len(text) - sep_pos - 1
        other = text.count("." if sep == "," else ",")

        is_decimal_sep = decimals in (1, 2) and (other > 0 or text.count(sep) == 1)
        # "1.234" sa 3 cifre iza je uvek hiljadni separator.
        if decimals == 3:
            is_decimal_sep = False

        if is_decimal_sep:
            head = text[:sep_pos].replace(".", "").replace(",", "")
            cleaned = f"{head}.{text[sep_pos + 1:]}"
        else:
            cleaned = text.replace(".", "").replace(",", "")

    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise PriceParseError(f"ne mogu da parsiram broj iz {raw!r}") from exc


def parse_price(text: str | None, default_currency: str = "EUR") -> Money | None:
    """Vraća prvu (najmanju) cenu iz teksta, ili None ako je 'na upit'."""
    if not text:
        return None
    if _NO_PRICE.search(text):
        return None

    matches = _NUMBER_RE.findall(text)
    if not matches:
        return None

    currency = detect_currency(text, default_currency)
    amounts: list[Decimal] = []
    for m in matches:
        try:
            value = parse_amount(m)
        except PriceParseError:
            continue
        # Godine i brojevi noći nisu cene.
        if 1900 <= value <= 2100 and value == value.to_integral_value():
            continue
        amounts.append(value)

    if not amounts:
        return None
    return Money(amount=min(amounts), currency=currency)


# Jedan ispravno napisan broj: hiljade u grupama po tri, najviše dve decimale. Razmak se
# priznaje kao separator hiljada samo iza jedne ili dve cifre ("1 234", "24 500"), jer
# "200 300" može biti i dve cene.
_CELL_NUMBER = re.compile(
    r"(?<![\d.,'])"
    r"(?:\d{1,3}(?:[.,']\d{3})+|\d{1,2}(?: \d{3})+|\d+)(?:[.,]\d{1,2})?"
    r"(?!\d|[.,']\d)"
)


def parse_price_cell(text: str, default_currency: str = "EUR") -> Money | None:
    """Cena iz ćelije cenovnika, gde se zna da broj JESTE cena.

    Razlika od `parse_price`: iznos 1950 se ne odbacuje kao godina, i od više brojeva se
    ne bira najmanji. Ćelija bez cifara daje `None`. Ćelija sa ciframa iz koje se ne može
    pouzdano pročitati tačno jedan pozitivan iznos diže `PriceParseError`, da pozivalac
    mora da je prijavi umesto da se cena tiho izgubi.
    """
    cleaned = " ".join(text.split())
    if not any(ch.isdigit() for ch in cleaned):
        return None

    match = _CELL_NUMBER.search(cleaned)
    if match is None:
        raise PriceParseError(f"nema ispravno napisanog broja: {text!r}")
    rest = f"{cleaned[: match.start()]} {cleaned[match.end() :]}"
    if any(ch.isdigit() for ch in rest):
        raise PriceParseError(f"više od jednog broja: {text!r}")

    amount = parse_amount(match.group(0))
    if amount <= 0:
        raise PriceParseError(f"iznos nije pozitivan: {text!r}")
    return Money(amount, detect_currency(cleaned, default_currency))


def parse_price_range(
    text: str | None, default_currency: str = "EUR"
) -> tuple[Money, Money] | None:
    """Za tekst tipa '349 - 599 EUR' vraća (min, max). Za jednu cenu vraća (x, x)."""
    if not text or _NO_PRICE.search(text):
        return None

    currency = detect_currency(text, default_currency)
    amounts: list[Decimal] = []
    for m in _NUMBER_RE.findall(text):
        try:
            value = parse_amount(m)
        except PriceParseError:
            continue
        if 1900 <= value <= 2100 and value == value.to_integral_value():
            continue
        amounts.append(value)

    if not amounts:
        return None
    return (Money(min(amounts), currency), Money(max(amounts), currency))


_DISCOUNT_RE = re.compile(
    r"(first\s*minute|last\s*minute|early\s*book\w*|akcij\w*|popust\w*|"
    r"-\s*\d{1,2}\s*%|\d{1,2}\s*%\s*popust\w*|specijaln\w+\s+ponud\w+)",
    re.IGNORECASE,
)


def detect_discount(text: str | None) -> str | None:
    if not text:
        return None
    m = _DISCOUNT_RE.search(text)
    return m.group(0).strip() if m else None
