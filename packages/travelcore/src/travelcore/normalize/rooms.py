"""Parsiranje oznaka soba u kapacitet.

Ovo je najsuptilniji deo normalizacije. Srpska notacija:

    1/1          jednokrevetna
    1/2          dvokrevetna
    1/2+1        dvokrevetna + pomoćni ležaj
    1/2+2        dvokrevetna + dva pomoćna
    1/3          trokrevetna
    1/4          četvorokrevetna
    1/2 FR       francuski ležaj (i dalje 2 osobe)
    A2/4         apartman, minimalno 2, maksimalno 4 osobe
    SU 2/4       studio 2-4
    AP2+2        apartman 2 + 2 pomoćna
    2/4          isto kao A2/4 kad je iz konteksta apartman

Ključno pravilo: ako je brojilac 1, radi se o hotelskoj notaciji "1/N = soba za N".
Ako je brojilac veći od 1, radi se o "min/max" notaciji apartmana.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .text import normalize_keep_symbols

_WORD_CAPACITY = {
    "jednokrevetna": 1,
    "jednokrevetni": 1,
    "single": 1,
    "dvokrevetna": 2,
    "dvokrevetni": 2,
    "double": 2,
    "twin": 2,
    "trokrevetna": 3,
    "trokrevetni": 3,
    "triple": 3,
    "cetvorokrevetna": 4,
    "cetvorokrevetni": 4,
    "quad": 4,
    "petokrevetna": 5,
    "sestokrevetna": 6,
}

_UNIT_HINTS = ("apartman", "apart", "studio", "ap", "su", "a", "vila", "kuca", "bungalov", "mobilna")

# 1/2+1 , 1/2 + 1 , 2/4 , A2/4 , AP 2+2 , SU2/4
_FRACTION_RE = re.compile(r"(?<!\d)(\d)\s*/\s*(\d)(?:\s*\+\s*(\d))?")
_PLUS_RE = re.compile(r"(?<!\d)(\d)\s*\+\s*(\d)(?!\d)")
_SINGLE_NUM_RE = re.compile(r"(?<!\d)(\d)\s*(?:os\w*|pax|pers\w*|kreveta?)(?!\d)")


@dataclass(frozen=True)
class RoomCapacity:
    """Kapacitet jedne smeštajne jedinice.

    adults      koliko punih ležaja (osnovni kapacitet)
    extra       koliko pomoćnih ležaja
    total       ukupno mesta
    is_unit     da li se plaća cela jedinica (apartman) umesto po osobi
    confident   da li smo sigurni; ako nije, adapter treba da loguje upozorenje
    """

    adults: int
    extra: int = 0
    is_unit: bool = False
    confident: bool = True

    @property
    def total(self) -> int:
        return self.adults + self.extra


def parse_room_code(code: str | None, *, assume_unit: bool | None = None) -> RoomCapacity:
    """Iz sirove oznake sobe izvlači kapacitet.

    assume_unit:
        True  -> tretiraj kao apartman/studio (cena po jedinici)
        False -> tretiraj kao hotelsku sobu
        None  -> pogodi iz teksta
    """
    if not code or not code.strip():
        return RoomCapacity(adults=2, confident=False)

    norm = normalize_keep_symbols(code)
    tokens = norm.split()
    is_unit = assume_unit if assume_unit is not None else any(
        t in _UNIT_HINTS for t in tokens
    ) or bool(re.match(r"^(a|ap|su|st)\d", norm.replace(" ", "")))

    # 1) razlomak
    m = _FRACTION_RE.search(norm)
    if m:
        numerator = int(m.group(1))
        denominator = int(m.group(2))
        plus = int(m.group(3)) if m.group(3) else 0

        if numerator == 1:
            # hotelska notacija: 1/N = soba za N osoba
            return RoomCapacity(adults=denominator, extra=plus, is_unit=is_unit)
        # apartmanska notacija: min/max
        base = numerator
        extra = max(0, denominator - numerator) + plus
        return RoomCapacity(adults=base, extra=extra, is_unit=True)

    # 2) N+M
    m = _PLUS_RE.search(norm)
    if m:
        return RoomCapacity(adults=int(m.group(1)), extra=int(m.group(2)), is_unit=is_unit)

    # 3) reč
    for token in tokens:
        if token in _WORD_CAPACITY:
            base = _WORD_CAPACITY[token]
            extra = 1 if re.search(r"\+\s*1|pomocn\w+", norm) else 0
            return RoomCapacity(adults=base, extra=extra, is_unit=is_unit)

    # 4) "za 4 osobe"
    m = _SINGLE_NUM_RE.search(norm)
    if m:
        return RoomCapacity(adults=int(m.group(1)), is_unit=is_unit)

    # 5) goli broj na kraju ("apartman 4")
    m = re.search(r"(?<!\d)(\d)(?!\d)\s*$", norm)
    if m and is_unit:
        return RoomCapacity(adults=int(m.group(1)), is_unit=True)

    return RoomCapacity(adults=2, confident=False, is_unit=is_unit)


_CHILD_WORD = (
    r"\b(?:(?:prvo|drugo|trece)\s+)?(?:dete|deteta|detetu|dec[aeiu]|decom|decij\w*|decj\w*|djec\w*|djet\w*|dijet\w*"
    r"|child\w*|beb\w+|infant\w*)\b"
)
_CHILD_WORD_RE = re.compile(_CHILD_WORD)
_INFANT_WORD_RE = re.compile(r"\b(?:beb\w+|infant\w*)\b")
_INFANT_AGE_RE = re.compile(r"\b(?:do\s*2\s*god|0\s*-\s*2\b)")  # i bez reči "beba" ili "dete"
# Posle broja ne sme da stoji nastavak datuma ("10.06"), procenat, cena ni broj noći.
_AGE_END = r"(?!\d|\.\d|\s*(?:procenat|eur\b|rsd\b|din|noc|dan|osob))"
_AGE_RANGE_RE = re.compile(
    r"(?<![\d./+])(?:"
    rf"(?:od\s*)?(?P<from1>\d{{1,2}})(?:\.00)?\s*-\s*(?P<to1>\d{{1,2}}(?:\.\d\d)?){_AGE_END}"
    r"|od\s*(?P<from2>\d{1,2})(?:\.00)?\s*(?:god\w*\.?\s*)?"
    rf"do\s*(?:navrsen\w*\s*)?(?P<to2>\d{{1,2}}(?:\.\d\d)?){_AGE_END}"
    rf"|\bdo\s*(?:navrsen\w*\s*)?(?P<to3>\d{{1,2}}(?:\.\d\d)?){_AGE_END}"
    r")(?P<years>\.?\s*god)?"
)
_WORD_TO_AGE = 60  # najviše znakova bez cifre između "dete" i uzrasta


@dataclass(frozen=True)
class ChildAges:
    """Jedno pravilo za decu: uzrast, obe granice uključene, i deo teksta koji mu pripada.

    `written_to` je granica kako je agencija napisala ("do 12", "2-12"), kad je izvor sme
    drugačije da pročita (`source.child_age_upper`); `age_to` je tada N-1. Prazno kad je granica
    doslovna ("11,99") ili je određuje sledeće pravilo ("0-2, 2-12").
    """

    age_from: int
    age_to: int
    text: str
    written_to: int | None = None


def parse_child_ages(text: str | None) -> list[ChildAges]:
    """'deca do 2 god besplatno, deca 2-12 50%' -> 0 do 1 i 2 do 11. Prazno kad uzrasta nema.

    'do 12', 'od 2 do 12', 'do navršenih 12' i '2-12' se čitaju isto: najviše 11, jer dete od 12
    godina ne sme da dobije nižu cenu od stvarne (PORUKA 063, ADR 0006 tačka 32). '11,99' je
    doslovno 11. Kad se dva pravila dodiruju ('0-2, 2-12'), zajednički uzrast pripada kasnijem.
    """
    if not text:
        return []
    marked = re.sub(r"(\d),(\d\d)(?!\d)", r"\1.\2", text)
    for symbol, word in (("%", " procenat "), ("€", " eur "), ("\u2013", "-"), ("\u2014", "-")):
        marked = marked.replace(symbol, word)
    norm = normalize_keep_symbols(marked)
    words = list(_CHILD_WORD_RE.finditer(norm))

    # (početak u tekstu, od, do, napisana granica)
    rules: list[tuple[int, int, int, int | None]] = []
    for match in _AGE_RANGE_RE.finditer(norm):
        ages = _age_bounds(match)
        if ages is None or not words:
            continue
        before = [word for word in words if word.end() <= match.start()]
        gap = norm[before[-1].end() : match.start()] if before else None
        named = gap is not None and len(gap) <= _WORD_TO_AGE and not re.search(r"\d", gap)
        continues = bool(rules) and ages[0] in (rules[-1][2], rules[-1][2] + 1)
        if named or match["years"] or continues:
            start = before[-1].start() if named else match.start()
            rules.append((start, *ages))

    infant = _INFANT_WORD_RE.search(norm) or _INFANT_AGE_RE.search(norm)
    if infant and not any(age_from == 0 for _, age_from, _, _ in rules):
        rules = sorted([*rules, (infant.start(), 0, 1, None)])

    result = []
    for index, (start, age_from, age_to, written) in enumerate(rules):
        following = rules[index + 1] if index + 1 < len(rules) else None
        if following and age_from < age_to == following[1]:
            age_to -= 1
        if following and following[1] in (written, age_to + 1):
            # Granicu je odredilo sledeće pravilo, ne način čitanja izvora.
            written = None
        part = norm[start : following[0] if following else None].replace(" procenat", "%")
        result.append(ChildAges(age_from, age_to, part.strip(), written))
    return result


def _age_bounds(match: re.Match[str]) -> tuple[int, int, int | None] | None:
    """(od, do, napisana granica). "9.99" je do dana pred deseti rođendan, dakle 9, doslovno;
    "10.00", "do 10" i "2-10" su napisana granica 10, a podrazumevano najviše 9."""
    raw_to = match["to1"] or match["to2"] or match["to3"]
    years, _, fraction = raw_to.partition(".")
    if fraction not in ("", "00", "99"):
        return None  # datum ili cena, ne uzrast
    age_from = int(match["from1"] or match["from2"] or 0)
    if fraction == "99":
        age_to, written = int(years), None
    else:
        age_to, written = int(years) - 1, int(years)
    return (age_from, age_to, written) if age_from <= age_to <= 17 else None


def is_single_supplement(text: str | None) -> bool:
    if not text:
        return False
    norm = normalize_keep_symbols(text)
    return bool(
        re.search(r"(doplata za jednokrevetnu|single (supplement|use)|1/1 doplata|samac)", norm)
    )
