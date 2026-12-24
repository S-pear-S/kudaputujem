"""Obavezne doplate: polja koja ne smeju da se podrazumevaju i ono što čovek treba da pogleda."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from travelcore.enums import Payable, ProductKind, SurchargeKind, SurchargeUnit
from travelcore.models import AccommodationIn, DepartureIn, OfferIn, SurchargeIn
from travelcore.surcharges import says_included, surcharge_warnings

_REQUIRED = {"kind": "MANDATORY", "unit": "PER_PERSON", "payable": "ON_SITE"}


def _surcharge(**changes: Any) -> SurchargeIn:
    values: dict[str, Any] = {
        "name": "Taksa",
        "kind": SurchargeKind.MANDATORY,
        "unit": SurchargeUnit.PER_PERSON,
        "payable": Payable.IN_ADVANCE,
        "amount": Decimal(5),
        "currency": "EUR",
    }
    return SurchargeIn(**{**values, **changes})


def _offer(*on_offer: SurchargeIn, departure: tuple[SurchargeIn, ...] = ()) -> OfferIn:
    return OfferIn(
        source_slug="proba",
        external_id="1",
        product_kind=ProductKind.PACKAGE,
        title="Proba",
        url="https://primer.rs/1",
        accommodation=AccommodationIn(name="Vila"),
        surcharges=list(on_offer),
        departures=[
            DepartureIn(
                start_date=date(2027, 7, 1), end_date=date(2027, 7, 11), surcharges=list(departure)
            )
        ],
    )


@pytest.mark.parametrize("missing", sorted(_REQUIRED))
def test_vrsta_jedinica_i_mesto_placanja_moraju_da_budu_navedeni(missing: str) -> None:
    SurchargeIn.model_validate({"name": "Taksa", **_REQUIRED})
    values = {key: value for key, value in _REQUIRED.items() if key != missing}
    with pytest.raises(ValidationError, match=missing):
        SurchargeIn.model_validate({"name": "Taksa", **values})


def test_iznos_i_valuta_vaze_kao_kod_cene() -> None:
    assert _surcharge(currency=" eur ").currency == "EUR"
    assert _surcharge(amount=Decimal(0)).amount == 0
    with pytest.raises(ValidationError, match="negativna"):
        _surcharge(amount=Decimal(-5))
    with pytest.raises(ValidationError, match="ISO 4217"):
        _surcharge(currency="evra")


@pytest.mark.parametrize(
    ("text", "included"),
    [
        ("Boravišna taksa je uračunata u cenu", True),
        ("БОРАВИШНА ТАКСА ЈЕ УРАЧУНАТА У ЦЕНУ", True),  # noqa: RUF001
        ("Avio takse uključene", True),
        ("Cena uključuje boravišnu taksu", True),
        ("Taksa nije obavezna, uključena je u cenu", True),
        ("Boravišna taksa nije uračunata u cenu", False),
        ("Takse nisu uključene", False),
        ("Taksa nije u cenu uključena", False),
        ("Taksa nije u istaknutu cenu uračunata", False),
        ("Cena ne uključuje boravišnu taksu", False),
        ("Neuračunata taksa 2 €", False),
        ("Boravišna taksa se plaća na licu mesta", False),
        ("", False),
        (None, False),
    ],
)
def test_da_li_u_tekstu_pise_da_je_doplata_u_ceni(text: str | None, included: bool) -> None:
    assert says_included(text) is included


def test_upozorenje_je_samo_za_obaveznu_doplatu_na_ponudi_i_na_terminu() -> None:
    included = {"raw_text": "uračunato u cenu"}
    offer = _offer(
        _surcharge(name="Na ponudi", **included),
        _surcharge(name="Opciona", kind=SurchargeKind.OPTIONAL, **included),
        _surcharge(name="Prava", raw_text="plaća se na licu mesta"),
        departure=(_surcharge(name="Na terminu", **included),),
    )
    warnings = surcharge_warnings(offer)
    assert [w.split("'")[1] for w in warnings] == ["Na ponudi", "Na terminu"]
    assert "uračunato u cenu" in warnings[0]
