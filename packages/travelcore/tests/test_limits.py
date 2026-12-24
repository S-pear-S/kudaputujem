"""Granice velicine ponude (bezbednost-v2 B3, ZADATAK 115)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from travelcore import limits
from travelcore.enums import (
    Payable,
    ProductKind,
    SurchargeKind,
    SurchargeUnit,
    TransportType,
)
from travelcore.models import (
    AccommodationIn,
    DepartureIn,
    OfferIn,
    PriceIn,
    SurchargeIn,
    TransportLegIn,
)


def _offer(**changes: Any) -> OfferIn:
    departure = DepartureIn(
        start_date=date(2027, 7, 1),
        end_date=date(2027, 7, 11),
        prices=[PriceIn(room_code="1/2", amount=Decimal("300"))],
    )
    fields: dict[str, Any] = {
        "source_slug": "primer",
        "external_id": "1",
        "product_kind": ProductKind.PACKAGE,
        "title": "Vila Proba",
        "url": "https://primer.rs/ponuda/1",
        "accommodation": AccommodationIn(name="Vila Proba"),
        "departures": [departure],
    }
    return OfferIn(**(fields | changes))


def test_obicna_ponuda_je_u_granicama() -> None:
    assert limits.offer_problems(_offer()) == []


def test_tacno_na_granici_prolazi() -> None:
    offer = _offer(
        title="x" * limits.SHORT_TEXT,
        url="https://primer.rs/" + "x" * (limits.URL - len("https://primer.rs/")),
        description="x" * limits.LONG_TEXT,
        images=["https://primer.rs/a.jpg"] * limits.LIST_ITEMS,
    )
    assert limits.offer_problems(offer) == []


def _leg() -> TransportLegIn:
    return TransportLegIn(mode=TransportType.BUS, from_place_raw="Beograd", to_place_raw="Hanioti")


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"title": "x" * 501}, "title: 501 znakova, najviše je 500"),
        ({"url": "https://primer.rs/" + "x" * 2048}, "url: 2066 znakova, najviše je 2048"),
        ({"description": "x" * 5001}, "description: 5001 znakova, najviše je 5000"),
        ({"images": ["https://primer.rs/a.jpg"] * 51}, "images: 51 stavki, najviše je 50"),
        ({"highlights": ["x" * 501]}, "highlights[]: 501 znakova, najviše je 500"),
        (
            {"raw_attributes": {"a": "x" * 10_000}},
            "raw_attributes: 10009 bajtova, najviše je 10000",
        ),
        (
            {
                "surcharges": [
                    SurchargeIn(
                        name="Taksa",
                        kind=SurchargeKind.MANDATORY,
                        unit=SurchargeUnit.PER_PERSON,
                        payable=Payable.IN_ADVANCE,
                    )
                ]
                * 51
            },
            "surcharges: 51 stavki, najviše je 50",
        ),
        (
            {"accommodation": AccommodationIn(name="x" * 501)},
            "accommodation.name: 501 znakova, najviše je 500",
        ),
        (
            {"accommodation": AccommodationIn(name="Vila", amenities=["x"] * 51)},
            "accommodation.amenities: 51 stavki, najviše je 50",
        ),
    ],
)
def test_preko_granice_se_prijavljuje_sa_mestom(changes: dict[str, Any], problem: str) -> None:
    assert limits.offer_problems(_offer(**changes)) == [problem]


def test_termin_cena_i_put_imaju_granice() -> None:
    departure = DepartureIn(
        start_date=date(2027, 7, 1),
        end_date=date(2027, 7, 11),
        prices=[PriceIn(room_code="1/2", amount=Decimal("300"), notes="x" * 5001)],
        legs=[_leg()] * 21,
        surcharges=[
            SurchargeIn(
                name="Taksa",
                kind=SurchargeKind.MANDATORY,
                unit=SurchargeUnit.PER_PERSON,
                payable=Payable.IN_ADVANCE,
                raw_text="x" * 5001,
            )
        ],
    )
    assert limits.offer_problems(_offer(departures=[departure])) == [
        "termin 2027-07-01 surcharges.raw_text: 5001 znakova, najviše je 5000",
        "termin 2027-07-01 legs: 21 stavki, najviše je 20",
        "termin 2027-07-01 notes: 5001 znakova, najviše je 5000",
    ]
