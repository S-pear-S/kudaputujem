"""Obavezne doplate: zbir za jedan termin i jedan sastav putnika, i ono što čovek treba da pogleda.

Pravila su iz `docs/design/cena-sa-doplatama-v1.md`, odeljak 2. Funkcije su čiste: ne čitaju bazu ni
kurs, i ne zaokružuju ništa dok `Totals.price` ne vrati iznos.

Dva pravila važe svuda: ono što ne znamo se ispisuje, a ne računa kao nula, i kad tekst agencije
dopušta dva čitanja, zbir ne sme da bude manji od stvarnog.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from .enums import Payable, SurchargeCode, SurchargeKind, SurchargeUnit
from .models import DepartureIn, OfferIn, SurchargeIn
from .normalize.text import normalize

_CENTS = Decimal("0.01")
_PER_NIGHT = (SurchargeUnit.PER_PERSON_PER_NIGHT, SurchargeUnit.PER_UNIT_PER_NIGHT)
_PER_ROOM = (SurchargeUnit.PER_UNIT, SurchargeUnit.PER_UNIT_PER_NIGHT)
_INCLUDED = re.compile(r"\b(uracunat|ukljuc)")
#: "nije uključena u cenu", "nisu uračunate", "ne uključuje": doplata je prava. Između smeju da
#: stoje samo reči "u cenu", jer u "nije obavezna, uključena je" uključena ostaje uključena.
_NOT_INCLUDED = re.compile(
    r"\b(nije|nisu|ne|bez)( u( \w+)? cenu)? (uracunat|ukljuc)\w*|\bneu(racunat|kljuc)\w*"
)


class UnknownReason(StrEnum):
    NO_AMOUNT = "NO_AMOUNT"
    NO_CURRENCY = "NO_CURRENCY"
    NO_RATE = "NO_RATE"
    #: Doplata po noći na terminu bez noćenja: broj noći ne znamo, a nula bi sakrila doplatu.
    NO_NIGHTS = "NO_NIGHTS"
    #: Termin menja jednu od više doplata istog koda sa ponude, a ne kaže koju.
    AMBIGUOUS = "AMBIGUOUS"


@dataclass(frozen=True)
class Applied:
    """Obavezne doplate koje važe za jedan termin, posle zamene i bez ponavljanja."""

    surcharges: tuple[SurchargeIn, ...]
    #: Doplate termina za koje se ne zna šta na ponudi zamenjuju. One su i u `surcharges`.
    ambiguous: tuple[SurchargeIn, ...] = ()
    #: Koliko je potpuno istih izostavljeno. Mogu biti i dve prave takse, pa se broje u krugu.
    duplicates: int = 0


@dataclass(frozen=True)
class Item:
    surcharge: SurchargeIn
    #: Za ceo sastav i ceo boravak, u valuti doplate, nezaokruženo.
    amount: Decimal
    currency: str


@dataclass(frozen=True)
class Unknown:
    surcharge: SurchargeIn
    reason: UnknownReason
    #: Za ceo sastav i boravak, kad nedostaje samo kurs. Tada znamo koliko je, ali ne u dinarima.
    amount: Decimal | None = None


@dataclass(frozen=True)
class Price:
    """Ukupna cena u jednoj valuti; `in_advance`, `on_site` i `not_stated` uvek daju `total`."""

    total: Decimal
    in_advance: Decimal
    on_site: Decimal
    #: Doplate za koje izvor ne kaže gde se plaćaju.
    not_stated: Decimal
    currency: str


@dataclass(frozen=True)
class Totals:
    items: tuple[Item, ...] = ()
    unknown: tuple[Unknown, ...] = ()
    rates: Mapping[str, Decimal] = field(default_factory=dict)

    def by_currency(self, payable: Payable | None = None) -> dict[str, Decimal]:
        """Poznate doplate po valuti, nezaokružene."""
        sums: dict[str, Decimal] = {}
        for item in self.items:
            if payable is None or item.surcharge.payable is payable:
                sums[item.currency] = sums.get(item.currency, Decimal(0)) + item.amount
        return sums

    def price(self, base: Decimal, base_currency: str, currency: str) -> Price:
        """Osnovna cena i poznate doplate u `currency`. Zaokružuje se jednom, na kraju, pa se ono
        što se plaća agenciji dobija oduzimanjem; inače delovi ne bi uvek dali zbir."""
        parts = self.by_currency()
        parts[base_currency] = parts.get(base_currency, Decimal(0)) + base
        total = self._convert(parts, currency)
        on_site = self.converted(Payable.ON_SITE, currency)
        not_stated = self.converted(Payable.NOT_STATED, currency)
        return Price(total, total - on_site - not_stated, on_site, not_stated, currency)

    def converted(self, payable: Payable, currency: str) -> Decimal:
        """Poznate doplate koje se plaćaju na jednom mestu, u `currency`."""
        return self._convert(self.by_currency(payable), currency)

    def _convert(self, parts: Mapping[str, Decimal], currency: str) -> Decimal:
        return _in_currency(parts, currency, self.rates).quantize(_CENTS, rounding=ROUND_HALF_UP)


def applied(offer: Iterable[SurchargeIn], departure: Iterable[SurchargeIn]) -> Applied:
    """Doplata termina zamenjuje doplatu ponude istog koda; kod `OTHER` se poredi i ime.

    Kad ponuda ima više doplata istog koda, ne zna se koja je zamenjena. Izostavlja se onoliko
    najmanjih koliko ih termin navodi, i to samo kad mogu da se porede (ista jedinica i valuta);
    inače ostaju sve. Tako zbir nije manji ni po jednom čitanju, a termin nosi oznaku.
    """
    from_offer, repeated = _distinct(offer)
    from_departure, repeated_here = _distinct(departure)
    kept: list[SurchargeIn] = []
    ambiguous: list[SurchargeIn] = []
    for key, group in _by_key(from_offer).items():
        replacements = [s for s in from_departure if _key(s) == key]
        if not replacements:
            kept.extend(group)
        elif len(group) > 1:
            ambiguous.extend(replacements)
            kept.extend(_without_smallest(group, len(replacements)))
    return Applied((*kept, *from_departure), tuple(ambiguous), repeated + repeated_here)


def add_up(
    surcharges: Applied,
    *,
    travellers: int,
    nights: int,
    rooms: int,
    rates: Mapping[str, Decimal],
) -> Totals:
    """`travellers` su svi putnici, i deca i bebe; `rates` je vrednost jedinice valute u RSD."""
    if travellers < 1 or rooms < 1 or nights < 0:
        raise ValueError(f"nemoguć sastav: {travellers} putnika, {rooms} soba, {nights} noći")
    items: list[Item] = []
    unknown = [Unknown(s, UnknownReason.AMBIGUOUS) for s in surcharges.ambiguous]
    for surcharge in surcharges.surcharges:
        reason = _unknown(surcharge, nights, rates)
        times = multiplier(surcharge.unit, travellers=travellers, nights=nights, rooms=rooms)
        if reason is not None:
            amount: Decimal | None = None
            if reason is UnknownReason.NO_RATE and surcharge.amount is not None:
                amount = surcharge.amount * times
            unknown.append(Unknown(surcharge, reason, amount))
        elif surcharge.amount and surcharge.currency:  # iznos 0 je poznat i ne menja zbir
            items.append(Item(surcharge, surcharge.amount * times, surcharge.currency))
    return Totals(tuple(items), tuple(unknown), rates)


def per_room(
    surcharges: Applied, *, nights: int, rates: Mapping[str, Decimal], currency: str
) -> Decimal:
    """Poznate doplate za jednu sobu i ceo boravak, nezaokruženo: po njima solver bira sobe."""
    only = Applied(tuple(s for s in surcharges.surcharges if s.unit in _PER_ROOM))
    if not only.surcharges:
        return Decimal(0)
    sums = add_up(only, travellers=1, nights=nights, rooms=1, rates=rates)
    return _in_currency(sums.by_currency(), currency, rates)


def multiplier(unit: SurchargeUnit, *, travellers: int, nights: int, rooms: int) -> int:
    match unit:
        case SurchargeUnit.PER_PERSON:
            return travellers
        case SurchargeUnit.PER_PERSON_PER_NIGHT:
            return travellers * nights
        case SurchargeUnit.PER_UNIT:
            return rooms
        case SurchargeUnit.PER_UNIT_PER_NIGHT:
            return rooms * nights
        case SurchargeUnit.PER_BOOKING:
            return 1


def surcharge_warnings(offer: OfferIn) -> list[str]:
    """Doplate koje čovek treba da pogleda. Ponuda se zbog njih ne odbija."""
    warnings = [
        f"doplata {s.name[:80]!r} je obavezna, a u tekstu piše da je u ceni: "
        f"{(s.raw_text or '')[:200]!r}"
        for s in (*offer.surcharges, *(s for d in offer.departures for s in d.surcharges))
        if s.kind is SurchargeKind.MANDATORY and says_included(s.raw_text)
    ]
    warnings.extend(
        f"doplata {s.name[:80]!r} nema valutu, upisuje se u valuti ponude ({offer.currency})"
        for s in (*offer.surcharges, *(s for d in offer.departures for s in d.surcharges))
        if s.amount and s.currency is None
    )
    _, repeated = _distinct(offer.surcharges)
    if repeated:
        warnings.append(f"potpuno istih doplata na ponudi: {repeated}, računa se jedna")
    for departure in offer.departures:
        warnings.extend(_departure_warnings(offer, departure))
    return warnings


def says_included(text: str | None) -> bool:
    return bool(_INCLUDED.search(_NOT_INCLUDED.sub(" ", normalize(text or ""))))


def _departure_warnings(offer: OfferIn, departure: DepartureIn) -> Iterable[str]:
    where = f"termin {departure.start_date}"
    _, repeated = _distinct(departure.surcharges)
    if repeated:
        yield f"{where}: potpuno istih doplata: {repeated}, računa se jedna"
    names = sorted({s.name[:80] for s in applied(offer.surcharges, departure.surcharges).ambiguous})
    if names:
        yield f"{where}: ne zna se koju doplatu ponude menja {', '.join(names)}"


def _unknown(
    surcharge: SurchargeIn, nights: int, rates: Mapping[str, Decimal]
) -> UnknownReason | None:
    if surcharge.amount is None:
        return UnknownReason.NO_AMOUNT
    if surcharge.amount == 0:
        return None
    if surcharge.currency is None:
        return UnknownReason.NO_CURRENCY
    if surcharge.unit in _PER_NIGHT and nights == 0:
        return UnknownReason.NO_NIGHTS
    if surcharge.currency != "RSD" and surcharge.currency not in rates:
        return UnknownReason.NO_RATE
    return None


def _in_currency(
    parts: Mapping[str, Decimal], currency: str, rates: Mapping[str, Decimal]
) -> Decimal:
    """U istoj valuti se ne preračunava ništa, pa kurs ne mora ni da postoji."""
    same = parts.get(currency, Decimal(0))
    others = [
        amount * _rate(rates, other)
        for other, amount in parts.items()
        if other != currency and amount
    ]
    return same + sum(others, Decimal(0)) / _rate(rates, currency) if others else same


def _rate(rates: Mapping[str, Decimal], currency: str) -> Decimal:
    return Decimal(1) if currency == "RSD" else rates[currency]


def _key(surcharge: SurchargeIn) -> tuple[SurchargeCode, str]:
    other = surcharge.code is SurchargeCode.OTHER
    return surcharge.code, normalize(surcharge.name) if other else ""


def _by_key(
    surcharges: Iterable[SurchargeIn],
) -> dict[tuple[SurchargeCode, str], list[SurchargeIn]]:
    groups: dict[tuple[SurchargeCode, str], list[SurchargeIn]] = {}
    for surcharge in surcharges:
        groups.setdefault(_key(surcharge), []).append(surcharge)
    return groups


def _distinct(surcharges: Iterable[SurchargeIn]) -> tuple[list[SurchargeIn], int]:
    """Samo obavezne, bez potpuno istih, i koliko je istih izostavljeno."""
    found: list[SurchargeIn] = []
    repeated = 0
    for surcharge in surcharges:
        if surcharge.kind is not SurchargeKind.MANDATORY:
            continue
        if surcharge in found:
            repeated += 1
        else:
            found.append(surcharge)
    return found, repeated


def _without_smallest(group: Sequence[SurchargeIn], count: int) -> list[SurchargeIn]:
    comparable = len({(s.unit, s.currency) for s in group}) == 1
    if not comparable or any(s.amount is None for s in group):
        return list(group)
    return sorted(group, key=lambda s: s.amount or Decimal(0))[count:]
