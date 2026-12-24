"""Pretraga sa decom ili zadatim brojem soba: cena iz solvera za svaki termin (varijanta c).

Indeks nosi samo cene za odrasle. Ovde se za svaki termin koji prođe filtere računa cena za
traženi sastav, pa se tek onda primenjuju pravila koja zavise od cene: sklanjanje reda bez prevoza,
izbor termina koji predstavlja ponudu, zbir i redosled. Ista pravila za odrasle su u SQL-u u
`service.py`; ovde su prepisana korak po korak (docs/design/search-v2.md, odeljak 4).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from itertools import groupby
from typing import Any

from travelcore.enums import ChildAgeOn, PriceSlot

from ..pricing.occupancy import PriceOption, Solution
from ..pricing.surcharges import Amounts
from .models import SortBy, SortDirection

#: Ista podrazumevana gornja granica uzrasta kao u solveru (`_build_room_types`).
_DEFAULT_AGE_TO = {PriceSlot.CHILD: 11, PriceSlot.INFANT: 1}


def compress_ages(options: Sequence[PriceOption], child_ages: Sequence[int]) -> tuple[int, ...]:
    """Svako dete dobija najmanji uzrast koji u ovom terminu pada u iste dečje cene.

    Solver gleda uzrast samo kroz granice dečjih i bebinih cena, pa je cena ista, a manje
    različitih uzrasta znači manje stanja za pretragu (search-v2.md, 3.2).
    """
    brackets = [
        (
            o.child_age_from if o.child_age_from is not None else 0,
            o.child_age_to if o.child_age_to is not None else _DEFAULT_AGE_TO[o.slot],
        )
        for o in options
        if o.slot in _DEFAULT_AGE_TO
    ]

    def signature(age: int) -> tuple[bool, ...]:
        return tuple(low <= age <= high for low, high in brackets)

    first: dict[tuple[bool, ...], int] = {}
    for age in range(18):
        first.setdefault(signature(age), age)
    return tuple(sorted(first[signature(age)] for age in child_ages))


def ages_for(
    child_age_on: ChildAgeOn, adults: int, child_ages: Sequence[int]
) -> tuple[int, tuple[int, ...]]:
    """Odrasli i uzrast dece za solver, po danu na koji izvor računa uzrast.

    Uzrast iz pretrage važi na dan polaska (ADR 0006 tačka 3). Izvor koji gleda dan povratka
    može dete računati kao godinu starije, a rođendan ne znamo, pa se računa tako: dete na granici
    plaća po starijem uzrastu, a dete od 17 kao odrasli (tačka 32, PORUKA 065).
    """
    if child_age_on is ChildAgeOn.DEPARTURE:
        return adults, tuple(child_ages)
    older = [age + 1 for age in child_ages]
    return adults + sum(age > 17 for age in older), tuple(age for age in older if age <= 17)


@dataclass(frozen=True)
class Candidate:
    """Termin koji je prošao filtere, sa cenom za traženi sastav ako je ima."""

    offer_id: int
    agency_id: int
    accommodation_id: int | None
    last_seen_at: datetime
    departure_id: int
    start_date: date
    nights: int
    transport_included: bool
    state: str
    #: Da li ponuda ima aktivan termin među onima koji su prošli filtere; puni `shown_departures`.
    offer_is_active: bool = False
    solution: Solution | None = None
    amounts: Amounts | None = None
    child_age_on: ChildAgeOn = ChildAgeOn.DEPARTURE

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Candidate:
        return cls(
            offer_id=row["id"],
            agency_id=row["agency_id"],
            accommodation_id=row["accommodation_id"],
            last_seen_at=row["last_seen_at"],
            departure_id=row["departure_id"],
            start_date=row["start_date"],
            nights=row["nights"],
            transport_included=row["transport_included"],
            state=row["state"],
            child_age_on=ChildAgeOn(row.get("child_age_on", ChildAgeOn.DEPARTURE)),
        )

    def priced(self, solution: Solution, amounts: Amounts) -> Candidate:
        return replace(self, solution=solution, amounts=amounts)

    @property
    def total_rsd(self) -> Decimal | None:
        return None if self.amounts is None else self.amounts.total_rsd

    @property
    def surcharges_unknown(self) -> bool:
        return self.amounts is not None and self.amounts.surcharges_unknown


@dataclass(frozen=True)
class Chosen:
    """Termin koji predstavlja ponudu, i koliko termina ponude ima cenu."""

    candidate: Candidate
    matching_departures: int


@dataclass
class Totals:
    matching: int = 0
    priced: int = 0
    unavailable: int = 0
    agencies: int = 0
    page: list[Chosen] = field(default_factory=list)


def within_price(
    candidates: Iterable[Candidate], low: Decimal | None, high: Decimal | None
) -> list[Candidate]:
    """Kao filter cene nad indeksom: termin bez cene otpada čim je granica zadata."""
    if low is None and high is None:
        return list(candidates)
    return [
        c
        for c in candidates
        if c.total_rsd is not None
        and (low is None or c.total_rsd >= low)
        and (high is None or c.total_rsd <= high)
    ]


def shown_departures(candidates: list[Candidate]) -> list[Candidate]:
    """Neaktivan termin ostaje samo kad ponuda nema nijedan aktivan koji je prošao filtere,
    i filter cene (`candidate` u SQL-u)."""
    active = {c.offer_id for c in candidates if c.state == "ACTIVE"}
    return [
        replace(c, offer_is_active=c.offer_id in active)
        for c in candidates
        if c.state == "ACTIVE" or c.offer_id not in active
    ]


def drop_replaced_by_transport(candidates: list[Candidate]) -> list[Candidate]:
    """Termin bez prevoza otpada kad ista agencija za isti smeštaj i termin nudi i svoj prevoz,
    i to sa cenom za ovaj sastav. Zato ide posle solvera (search-v2.md, odeljak 4, korak 3)."""
    with_transport = [c for c in candidates if c.transport_included and c.total_rsd is not None]

    def replaced(c: Candidate) -> bool:
        return not c.transport_included and any(
            t.agency_id == c.agency_id
            and c.accommodation_id is not None
            and t.accommodation_id == c.accommodation_id
            and t.start_date == c.start_date
            and t.nights == c.nights
            and (t.offer_is_active or not c.offer_is_active)
            for t in with_transport
        )

    return [c for c in candidates if not replaced(c)]


def choose(candidates: list[Candidate], sort_by: SortBy, direction: SortDirection) -> list[Chosen]:
    """Ponudu predstavlja najjeftiniji termin, a kod sortiranja po datumu prvi po redu. Termin
    bez cene je na redu tek kad ponuda nema nijedan sa cenom."""
    by_date = sort_by is SortBy.DATE
    descending = direction is SortDirection.DESC

    def rank(c: Candidate) -> tuple[Any, ...]:
        day = c.start_date.toordinal()
        first = (-day if descending else day) if by_date else 0
        price = c.total_rsd or 0
        return (c.total_rsd is None, first, price, c.surcharges_unknown, day, c.departure_id)

    chosen = []
    ordered = sorted(candidates, key=lambda c: c.offer_id)
    for _, group in groupby(ordered, key=lambda c: c.offer_id):
        departures = list(group)
        best = min(departures, key=rank)
        priced = sum(1 for c in departures if c.total_rsd is not None)
        chosen.append(Chosen(best, priced))
    return chosen


_SORT_KEY: dict[SortBy, Callable[[Candidate], Any]] = {
    SortBy.PRICE: lambda c: c.total_rsd,
    SortBy.DATE: lambda c: c.start_date,
    SortBy.NIGHTS: lambda c: c.nights,
    SortBy.UPDATED: lambda c: c.last_seen_at,
}


def page(
    chosen: list[Chosen], sort_by: SortBy, direction: SortDirection, limit: int, offset: int
) -> Totals:
    """Zbir i jedna strana, kao `totals` i `page` u SQL-u: aktivne prve, pa po izabranoj koloni,
    pa po ponudi. Na strani su samo ponude sa cenom. Kod iste cene je prva ona bez nepoznate
    doplate."""
    totals = Totals(
        matching=sum(1 for c in chosen if c.candidate.offer_is_active),
        priced=sum(
            1 for c in chosen if c.candidate.offer_is_active and c.candidate.total_rsd is not None
        ),
        unavailable=sum(
            1
            for c in chosen
            if not c.candidate.offer_is_active and c.candidate.total_rsd is not None
        ),
        agencies=len({c.candidate.agency_id for c in chosen if c.candidate.total_rsd is not None}),
    )
    listed = sorted(
        (c for c in chosen if c.candidate.total_rsd is not None),
        key=lambda c: c.candidate.offer_id,
    )
    if sort_by is SortBy.PRICE:
        listed.sort(key=lambda c: c.candidate.surcharges_unknown)
    key = _SORT_KEY[sort_by]
    listed.sort(key=lambda c: key(c.candidate), reverse=direction is SortDirection.DESC)
    listed.sort(key=lambda c: not c.candidate.offer_is_active)
    totals.page = listed[offset : offset + limit]
    return totals
