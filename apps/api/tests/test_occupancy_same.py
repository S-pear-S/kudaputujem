"""Solver daje isto rešenje kao pre ubrzanja (ZADATAK 104, PORUKA 079): za ceo slučajni skup
ista cena i isti raspored soba, redom kako ih je solver dao. Redosled pretrage se ne menja.

Slučajni skup je isti pri svakom pokretanju (seme je stalno). Rešenja su zapisana starim solverom,
pre ubrzanja, u `fixtures/occupancy_before.json`. Generator se ne menja, inače zapis ne važi.

    python apps/api/tests/test_occupancy_same.py   # ponovo zapisuje rešenja, samo uz odluku
"""

from __future__ import annotations

import json
import random
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from travelcore.enums import PriceSlot, PricingBasis

from travelapi.pricing.occupancy import MAX_ROOMS, OccupancySolver, Party, PriceOption, Solution

SEED = 104
CASES = 600
BEFORE = Path(__file__).with_name("fixtures") / "occupancy_before.json"

_ROOMS = (
    ("1/1", 1, 0),
    ("1/2", 2, 0),
    ("1/2+1", 2, 1),
    ("1/2+2", 2, 2),
    ("1/3", 3, 0),
    ("1/3+1", 3, 1),
    ("1/4", 4, 0),
    ("A2/4", 2, 2),
)


def _amount(rng: random.Random, low: int, high: int) -> Decimal:
    value = rng.randrange(low, high)
    # i ista vrednost sa različitom skalom, i iznosi sa centima
    return rng.choice(
        [Decimal(value), Decimal(f"{value}.00"), Decimal(f"{value}.{rng.randrange(100):02d}")]
    )


def _room(
    rng: random.Random, code: str, adults: int, extra: int, base: Decimal
) -> list[PriceOption]:
    per_night = rng.random() < 0.15
    basis = PricingBasis.PER_PERSON_PER_NIGHT if per_night else PricingBasis.PER_PERSON_PER_STAY
    common: dict[str, Any] = {
        "room_code": code,
        "capacity_adults": adults,
        "capacity_extra": extra,
        "currency": "EUR",
        "room_name": rng.choice([None, f"Soba {code}"]),
        "capacity_total": rng.choice([None, adults + extra, adults + extra + 1]),
        "min_paying": rng.choice([None, None, None, adults]),
    }
    if rng.random() < 0.12:
        unit = PricingBasis.PER_UNIT_PER_NIGHT if per_night else PricingBasis.PER_UNIT_PER_STAY
        return [PriceOption(slot=PriceSlot.UNIT, pricing_basis=unit, amount=base * 3, **common)]
    out = [PriceOption(slot=PriceSlot.ADULT, pricing_basis=basis, amount=base, **common)]
    if rng.random() < 0.3:
        out.append(
            PriceOption(
                slot=PriceSlot.ADULT,
                pricing_basis=basis,
                amount=base + _amount(rng, 0, 40),
                **common,
            )
        )
    if extra and rng.random() < 0.5:
        out.append(
            PriceOption(
                slot=PriceSlot.EXTRA_BED,
                pricing_basis=basis,
                amount=_amount(rng, 50, 400),
                **common,
            )
        )
    if adults >= 2 and rng.random() < 0.4:
        out.append(
            PriceOption(
                slot=PriceSlot.SINGLE_SUPPLEMENT,
                pricing_basis=basis,
                amount=_amount(rng, 20, 200),
                **common,
            )
        )
    for _ in range(rng.choice([0, 1, 2, 3])):
        low = rng.randrange(0, 12)
        out.append(
            PriceOption(
                slot=PriceSlot.CHILD,
                pricing_basis=basis,
                amount=_amount(rng, 0, 400),
                child_age_from=rng.choice([None, low]),
                child_age_to=rng.choice([None, low + rng.randrange(0, 8)]),
                **common,
            )
        )
    if rng.random() < 0.35:
        out.append(
            PriceOption(
                slot=PriceSlot.INFANT,
                pricing_basis=basis,
                amount=_amount(rng, 0, 50),
                child_age_from=rng.choice([None, 0]),
                child_age_to=rng.choice([None, 1, 2]),
                **common,
            )
        )
    return out


def cases() -> list[tuple[list[PriceOption], Party, int]]:
    rng = random.Random(SEED)
    out = []
    for _ in range(CASES):
        options: list[PriceOption] = []
        for code, adults, extra in rng.sample(_ROOMS, rng.randrange(1, 6)):
            options += _room(rng, code, adults, extra, _amount(rng, 100, 900))
        rng.shuffle(options)
        party = Party(
            adults=rng.randrange(1, 7),
            child_ages=tuple(rng.randrange(0, 18) for _ in range(rng.randrange(0, 5))),
            rooms=rng.choice([None, None, None, 1, 2, 3]),
        )
        out.append((options, party, rng.choice([7, 10, 14])))
    return out


def as_json(solution: Solution | None) -> dict[str, Any] | None:
    if solution is None:
        return None
    return {
        "total": str(solution.total),
        "currency": solution.currency,
        "rooms": [
            {
                "room_code": room.room_code,
                "room_name": room.room_name,
                "adults": room.adults,
                "child_ages": list(room.child_ages),
                "amount": str(room.amount),
                "child_as_adult": room.child_as_adult,
            }
            for room in solution.rooms
        ],
    }


def solve_all() -> list[dict[str, Any] | None]:
    solver = OccupancySolver()
    return [as_json(solver.solve(options, party, nights)) for options, party, nights in cases()]


def test_ceo_slucajni_skup_daje_isto_resenje_kao_pre() -> None:
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    assert len(before) == CASES
    now = solve_all()
    different = [i for i, (old, new) in enumerate(zip(before, now, strict=True)) if old != new]
    assert different == [], f"drugačije rešenje u slučajevima {different[:10]}"


def test_skup_pokriva_vise_soba_decu_i_nemoguce() -> None:
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    solved = [case for case in before if case is not None]
    assert len(solved) < len(before)  # ima i sastava koji ne staju
    assert sum(len(case["rooms"]) > 1 for case in solved) > 100
    assert sum(any(room["child_ages"] for room in case["rooms"]) for case in solved) > 100
    assert sum(any(room["child_as_adult"] for room in case["rooms"]) for case in solved) > 100


@pytest.mark.parametrize("tax", [Decimal("0.37"), Decimal(35), Decimal(400)])
def test_najmanji_zbir_nad_slucajnim_skupom(tax: Decimal) -> None:
    """Provera drugim putem: za svaki broj soba posebno, bez doplate, pa se doplata doda."""
    solver = OccupancySolver()
    changed = 0
    for options, party, nights in cases():
        solution = solver.solve(options, party, nights, tax)
        counts = [party.rooms] if party.rooms else range(1, MAX_ROOMS + 1)
        by_count = [
            (fixed.total + tax * count)
            for count in counts
            if (fixed := solver.solve(options, replace(party, rooms=count), nights))
        ]
        if solution is None:
            assert not by_count
            continue
        assert solution.total + tax * solution.room_count == min(by_count)
        plain = solver.solve(options, party, nights)
        changed += plain is not None and plain.room_count != solution.room_count
    assert changed or tax < 1, "skup ne sadrži slučaj u kome doplata menja sobe"


if __name__ == "__main__":
    lines = ",\n".join(json.dumps(case, separators=(",", ":")) for case in solve_all())
    BEFORE.write_text(f"[\n{lines}\n]\n", encoding="utf-8", newline="\n")
