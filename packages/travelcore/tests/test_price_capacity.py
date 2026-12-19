"""Kapacitetne kolone imaju jedno značenje (`docs/design/kapacitet-v1.md`).

`capacity_adults` su osnovni ležajevi, `capacity_extra` pomoćni, `capacity_total` njihov zbir.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError
from travelcore.models import PriceIn


def _price(**capacity: Any) -> PriceIn:
    return PriceIn(room_code="soba", amount=Decimal("60"), **capacity)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ({}, (2, 0, 2)),
        ({"capacity_adults": 3, "capacity_extra": 1}, (3, 1, 4)),
        ({"capacity_total": 4}, (4, 0, 4)),
        ({"capacity_total": 1}, (1, 0, 1)),
        ({"capacity_adults": 2, "capacity_total": 4}, (2, 2, 4)),
        ({"capacity_extra": 1, "capacity_total": 4}, (3, 1, 4)),
    ],
)
def test_missing_capacity_is_derived(given: dict[str, int], expected: tuple[int, ...]) -> None:
    price = _price(**given)
    assert (price.capacity_adults, price.capacity_extra, price.capacity_total) == expected


@pytest.mark.parametrize(
    "given",
    [
        {"capacity_adults": 3, "capacity_extra": 1, "capacity_total": 3},
        {"capacity_adults": 4, "capacity_total": 3},
        {"capacity_adults": 0},
        {"capacity_extra": -1},
        {"min_paying": 0},
    ],
)
def test_contradictory_capacity_is_rejected(given: dict[str, int]) -> None:
    with pytest.raises(ValidationError):
        _price(**given)


def test_capacity_survives_the_wire() -> None:
    price = _price(capacity_total=4, min_paying=4)
    assert PriceIn.model_validate(price.model_dump(mode="json")) == price
