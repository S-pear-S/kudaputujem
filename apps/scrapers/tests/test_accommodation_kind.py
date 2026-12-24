"""Vrsta smeštaja iz imena: jedna funkcija za oba adaptera (ZADATAK 127)."""

from __future__ import annotations

import pathlib
from datetime import date

import pytest
from travelcore.enums import AccommodationKind
from travelcore.normalize.accommodation import accommodation_kind

from travelscrape.adapters.oktopod import parse_hotel_page
from travelscrape.adapters.soleazur import parse_price_page

HOTEL = AccommodationKind.HOTEL
VILLA = AccommodationKind.VILLA
APARTMENT = AccommodationKind.APARTMENT
OTHER = AccommodationKind.OTHER

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
SOLEAZUR = (FIXTURES / "soleazur" / "display_prices.html").read_text(encoding="utf-8")
OKTOPOD = (FIXTURES / "oktopod" / "putovanje_vila_penny.html").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        # Prva vrsta u imenu
        ("Hotel Vila Maria", HOTEL),
        ("Vila Studio X", VILLA),
        ("Studio Vila Maria", APARTMENT),
        ("Apartmani Hotela Plaza", APARTMENT),
        ("Maria Hotel Vila", HOTEL),
        ("Mezoneta u vili Hotel", APARTMENT),
        # Samo cele reči
        ("Vilamar Beach", OTHER),
        ("Hotelijer Kosta", OTHER),
        ("Villaggio Mare", OTHER),
        ("Studiolo", OTHER),
        ("Ridos house", OTHER),
        # Oblici koje su adapteri čitali i ranije
        ("HOTELI SUNCE", HOTEL),
        ("Hotels Paradise", HOTEL),
        ("Aparthotel Sun", HOTEL),
        ("VILA PENNY", VILLA),
        ("Villas Lassi", VILLA),
        ("Apartmani Sunce", APARTMENT),
        ("Andrew's studios", APARTMENT),
        ("Mezoneta Rio", APARTMENT),
        # Granica reči je sve što nije slovo
        ("Vila_Nova", VILLA),
        ("Hotel3*", HOTEL),
        ("Kuća (vila)", VILLA),
    ],
)
def test_vrsta_je_prva_cela_rec_u_imenu(name: str, kind: AccommodationKind) -> None:
    assert accommodation_kind(name) == kind


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("Hotel Vila Maria", HOTEL),
        ("Vila Studio Maria", VILLA),
        ("Vilamar Beach", OTHER),
        ("Mezoneta Rio", APARTMENT),
        ("Aparthotel Sun", HOTEL),
    ],
)
def test_oba_adaptera_daju_istu_vrstu(name: str, kind: AccommodationKind) -> None:
    soleazur = [
        offer.accommodation.kind
        for offer in parse_price_page(SOLEAZUR.replace("<h6><a>Ridos house", f"<h6><a>{name}"))
        if offer.accommodation.name == name
    ]
    oktopod = [
        offer.accommodation.kind
        for offer in parse_hotel_page(
            OKTOPOD.replace("VILA PENNY", name.upper()),
            "https://www.oktopod.rs/sr/putovanje/vila-penny/1",
            reference=date(2026, 6, 1),
        )
    ]
    assert soleazur and oktopod
    assert set(soleazur) == set(oktopod) == {kind}


def test_vrste_iz_fixture_a_se_ne_menjaju() -> None:
    soleazur = {o.accommodation.name: o.accommodation.kind for o in parse_price_page(SOLEAZUR)}
    oktopod = {
        o.accommodation.name: o.accommodation.kind
        for o in parse_hotel_page(
            OKTOPOD, "https://www.oktopod.rs/sr/putovanje/vila-penny/1", reference=date(2026, 6, 1)
        )
    }
    assert soleazur == {
        "Ridos house": OTHER,
        "Andrew's studios": APARTMENT,
        "Vila Eleanna": VILLA,
        "Vila Zaharula, Lassi": VILLA,
    }
    assert oktopod == {"VILA PENNY": VILLA}
