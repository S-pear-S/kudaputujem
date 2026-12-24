"""Rešenje solvera se u jednom zahtevu ne računa ponovo za isti ulaz (ZADATAK 104).

Ključ mora da nosi ceo ulaz solvera: polje koje ne bi bilo u ključu dalo bi terminu tuđe
rešenje. Zato se ovde menja svako polje cene, sastav i broj noćenja, svaki posebno.
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal
from typing import Any

import pytest
from travelcore.enums import (
    ChildAgeOn,
    FxSource,
    Payable,
    PriceSlot,
    PricingBasis,
    SurchargeKind,
    SurchargeUnit,
)
from travelcore.models import SurchargeIn
from travelcore.surcharges import Applied

from travelapi.pricing.exchange import Rate
from travelapi.pricing.occupancy import Party, PriceOption
from travelapi.search import service
from travelapi.search.models import PartyParams

_PRICES = [
    PriceOption(
        "1/2", 2, 0, PriceSlot.ADULT, PricingBasis.PER_PERSON_PER_STAY, Decimal("300"), "EUR"
    ),
    PriceOption(
        "1/2+2",
        2,
        2,
        PriceSlot.CHILD,
        PricingBasis.PER_PERSON_PER_STAY,
        Decimal("100"),
        "EUR",
        room_name="Porodicna",
        child_age_from=2,
        child_age_to=11,
        capacity_total=4,
        min_paying=2,
    ),
    PriceOption(
        "1/2+2",
        2,
        2,
        PriceSlot.ADULT,
        PricingBasis.PER_PERSON_PER_NIGHT,
        Decimal("40"),
        "EUR",
        capacity_total=4,
    ),
]
_NONE = Decimal(0)
_RATES = {"EUR": Rate(Decimal("117"), None, FxSource.FALLBACK)}

_CHANGED: dict[str, Any] = {
    "room_code": "1/3",
    "room_name": "Druga",
    "capacity_adults": 3,
    "capacity_extra": 1,
    "capacity_total": 5,
    "slot": PriceSlot.EXTRA_BED,
    "pricing_basis": PricingBasis.PER_PERSON_PER_NIGHT,
    "amount": Decimal("100.00"),  # isti iznos, druga skala: tekst se razlikuje
    "currency": "USD",
    "child_age_from": 3,
    "child_age_to": 12,
    "min_paying": 3,
}


def test_svako_polje_cene_menja_kljuc() -> None:
    assert set(_CHANGED) == {f.name for f in dataclasses.fields(PriceOption)}
    who = Party(adults=2, child_ages=(5,))
    base = service._solve_key(_PRICES, who, 7, _NONE)
    for name, value in _CHANGED.items():
        changed = [_PRICES[0], dataclasses.replace(_PRICES[1], **{name: value}), _PRICES[2]]
        assert service._solve_key(changed, who, 7, _NONE) != base, name


@pytest.mark.parametrize(
    ("who", "nights", "prices"),
    [
        (Party(adults=3, child_ages=(5,)), 7, _PRICES),
        (Party(adults=2, child_ages=(6,)), 7, _PRICES),
        (Party(adults=2, child_ages=(5,), rooms=1), 7, _PRICES),
        (Party(adults=2, child_ages=(5,)), 10, _PRICES),
        (
            Party(adults=2, child_ages=(5,)),
            7,
            _PRICES[::-1],
        ),  # redosled cena menja ishod izjednačenja
    ],
    ids=["odrasli", "deca", "sobe", "nocenja", "redosled"],
)
def test_sastav_nocenja_i_redosled_menjaju_kljuc(
    who: Party, nights: int, prices: list[PriceOption]
) -> None:
    base = service._solve_key(_PRICES, Party(adults=2, child_ages=(5,)), 7, _NONE)
    assert service._solve_key(prices, who, nights, _NONE) != base


def _room_tax(amount: int) -> Applied:
    tax = SurchargeIn(
        name="Taksa",
        kind=SurchargeKind.MANDATORY,
        unit=SurchargeUnit.PER_UNIT,
        payable=Payable.ON_SITE,
        amount=Decimal(amount),
        currency="EUR",
    )
    return Applied((tax,))


def test_isti_ulaz_racuna_se_jednom_i_daje_isto_resenje(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    solve = service._solver.solve

    def counted(*args: Any) -> Any:
        calls.append(args)
        return solve(*args)

    monkeypatch.setattr(service._solver, "solve", counted)
    params = PartyParams.model_validate({"adults": 2, "childAges": [5]})
    solved: service.SolvedPrices = {}

    def price(prices: list[PriceOption], nights: int = 7, tax: int = 0) -> Any:
        return service.party_price(
            _RATES, prices, ChildAgeOn.DEPARTURE, params, nights, _room_tax(tax), solved
        )

    first = price(_PRICES)
    assert first is not None
    copy = [dataclasses.replace(option) for option in _PRICES]  # drugi termin, iste cene
    assert price(copy) == first
    assert len(calls) == 1
    assert price(_PRICES, nights=10) not in (None, first)  # cena po noci
    assert len(calls) == 2
    price(_PRICES, tax=10)  # ista cena, ali doplata po sobi moze da promeni sobe
    assert len(calls) == 3
    # bez keša svaki poziv računa
    without = service.party_price(
        _RATES, _PRICES, ChildAgeOn.DEPARTURE, params, 7, _room_tax(0)
    )
    assert without == first
    assert len(calls) == 4
