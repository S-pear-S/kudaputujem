"""Koraci pretrage sa decom koji ne traže bazu (docs/design/search-v2.md, odeljak 10)."""

from __future__ import annotations

import itertools
from datetime import UTC, date, datetime
from decimal import Decimal

from travelcore.enums import PriceSlot, PricingBasis
from travelcore.surcharges import Totals

from travelapi.pricing.occupancy import OccupancySolver, Party, PriceOption, Solution
from travelapi.pricing.surcharges import amounts
from travelapi.search.party import Candidate, compress_ages, drop_replaced_by_transport

_PER_PERSON = PricingBasis.PER_PERSON_PER_STAY


def _option(
    room: str,
    slot: PriceSlot,
    amount: str,
    child_age_from: int | None = None,
    child_age_to: int | None = None,
) -> PriceOption:
    adults = int(room[2]) if room.startswith("1/") else 1
    return PriceOption(
        room_code=room,
        capacity_adults=adults,
        capacity_extra=int(room[-1]) if "+" in room else 0,
        slot=slot,
        pricing_basis=_PER_PERSON,
        amount=Decimal(amount),
        currency="EUR",
        child_age_from=child_age_from,
        child_age_to=child_age_to,
    )


#: Dečje cene sa granicama koje se dodiruju i preklapaju, bebina cena i podrazumevane granice.
_OPTIONS = [
    _option("1/2", PriceSlot.ADULT, "400"),
    _option("1/2+1", PriceSlot.ADULT, "380"),
    _option("1/2+1", PriceSlot.CHILD, "150", child_age_from=2, child_age_to=6),
    _option("1/2+1", PriceSlot.CHILD, "220", child_age_from=7, child_age_to=13),
    _option("1/2+1", PriceSlot.INFANT, "30"),
    _option("1/3+1", PriceSlot.ADULT, "350"),
    _option("1/3+1", PriceSlot.CHILD, "0", child_age_from=0, child_age_to=4),
    _option("1/3+1", PriceSlot.CHILD, "190"),
]


def test_sazimanje_uzrasta_ne_menja_cenu() -> None:
    """Test 5: za svaki sastav do tri deteta cena je ista kao bez sažimanja."""
    solver = OccupancySolver()
    checked = 0
    for adults in (1, 2, 3):
        for count in (1, 2, 3):
            for ages in itertools.combinations_with_replacement(range(18), count):
                plain = solver.solve(_OPTIONS, Party(adults, ages), 7)
                short = solver.solve(_OPTIONS, Party(adults, compress_ages(_OPTIONS, ages)), 7)
                assert _summary(plain) == _summary(short), (adults, ages)
                checked += plain is not None
    assert checked > 1000


def test_sazimanje_spaja_samo_iste_cene() -> None:
    assert compress_ages(_OPTIONS, (5, 6, 3, 2)) == (2, 2, 5, 5)  # 0 do 4 besplatno u 1/3+1
    assert compress_ages(_OPTIONS, (1, 0)) == (0, 0)  # beba do 1
    assert len(set(compress_ages(_OPTIONS, (4, 5)))) == 2  # 4 je besplatno u 1/3+1
    assert compress_ages(_OPTIONS, (14, 17)) == (14, 14)
    assert compress_ages([_option("1/2", PriceSlot.ADULT, "400")], (3, 9, 17)) == (0, 0, 0)


def _summary(solution: Solution | None) -> tuple[str, str | None] | None:
    if solution is None:
        return None
    return str(solution.total), solution.child_pricing


def _candidate(departure_id: int, *, transport: bool, total: str | None) -> Candidate:
    candidate = Candidate(
        offer_id=departure_id,
        agency_id=1,
        accommodation_id=7,
        last_seen_at=datetime(2026, 8, 1, tzinfo=UTC),
        departure_id=departure_id,
        start_date=date(2026, 9, 7),
        nights=10,
        transport_included=transport,
        state="ACTIVE",
        offer_is_active=True,
    )
    if total is None:
        return candidate
    price = amounts(Decimal(total), "EUR", Decimal(1), Totals())
    return candidate.priced(Solution(Decimal(total), "EUR", []), price)


def test_red_bez_prevoza_ostaje_kad_red_sa_prevozom_nema_cenu() -> None:
    """Test 8: pravilo se primenjuje posle solvera."""
    own = _candidate(1, transport=False, total="500")
    unpriced_bus = _candidate(2, transport=True, total=None)
    assert drop_replaced_by_transport([own, unpriced_bus]) == [own, unpriced_bus]

    priced_bus = _candidate(3, transport=True, total="700")
    assert drop_replaced_by_transport([own, priced_bus]) == [priced_bus]
