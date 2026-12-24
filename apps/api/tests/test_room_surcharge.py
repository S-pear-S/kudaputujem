"""Doplata po sobi menja izbor soba (docs/design/cena-sa-doplatama-v1.md, odeljak 2).

`Solution.total` ostaje cena agencije bez doplate; zbir pravi `travelcore.surcharges`.
"""

from __future__ import annotations

from decimal import Decimal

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
from travelapi.pricing.occupancy import OccupancySolver, Party, PriceOption
from travelapi.search import service
from travelapi.search.models import PartyParams

_solver = OccupancySolver()


def _unit(code: str, beds: int, amount: int) -> PriceOption:
    return PriceOption(
        room_code=code,
        capacity_adults=beds,
        capacity_extra=0,
        slot=PriceSlot.UNIT,
        pricing_basis=PricingBasis.PER_UNIT_PER_STAY,
        amount=Decimal(amount),
        currency="EUR",
    )


#: Četvoro: dve sobe po 200 ili apartman za 420. Taksa je 10 po sobi i noći, 10 noći.
_PRICES = [_unit("1/2", 2, 200), _unit("A4", 4, 420)]
_TAX = Decimal(10) * 10


def _rooms_and_total(tax: Decimal) -> tuple[list[str], Decimal]:
    solution = _solver.minimum_for_adults(_PRICES, 4, 10, tax)
    assert solution is not None
    codes = [room.room_code for room in solution.rooms]
    return codes, solution.total + tax * solution.room_count


def test_primer_iz_dizajna() -> None:
    assert _rooms_and_total(Decimal(0)) == (["1/2", "1/2"], Decimal(400))
    assert _rooms_and_total(_TAX) == (["A4"], Decimal(520))  # dve sobe bi bile 600


def test_ukupno_ostaje_cena_agencije() -> None:
    solution = _solver.minimum_for_adults(_PRICES, 4, 10, _TAX)
    assert solution is not None
    assert (solution.total, [r.amount for r in solution.rooms]) == (Decimal(420), [Decimal(420)])


def test_zadat_broj_soba_se_postuje_i_sa_doplatom() -> None:
    solution = _solver.solve(_PRICES, Party(adults=4, rooms=2), 10, _TAX)
    assert solution is not None
    assert (solution.room_count, solution.total) == (2, Decimal(400))


def test_negativna_doplata_je_greska() -> None:
    with pytest.raises(ValueError, match="negativna"):
        _solver.solve(_PRICES, Party(adults=4), 10, Decimal(-1))
    with pytest.raises(ValueError, match="negativna"):
        _solver.minimum_for_adults(_PRICES, 4, 10, Decimal(-1))


def test_doplata_po_sobi_stize_do_izbora_soba_i_u_pretrazi() -> None:
    rates = {"EUR": Rate(Decimal(100), None, FxSource.FALLBACK)}
    params = PartyParams.model_validate({"adults": 4})
    kept: service.SolvedPrices = {}

    def rooms(tax: Decimal, solved: service.SolvedPrices | None = kept) -> int:
        surcharge = SurchargeIn(
            name="Taksa",
            kind=SurchargeKind.MANDATORY,
            unit=SurchargeUnit.PER_UNIT,
            payable=Payable.ON_SITE,
            amount=tax,
            currency="EUR",
        )
        found = service.party_price(
            rates, _PRICES, ChildAgeOn.DEPARTURE, params, 10, Applied((surcharge,)), solved
        )
        assert found is not None
        assert found[1].surcharge_amount == tax * found[0].room_count
        return found[0].room_count

    assert [rooms(Decimal(0)), rooms(_TAX), rooms(Decimal(0))] == [2, 1, 2]
    assert rooms(_TAX, None) == 1  # i bez zapamćenih rešenja
