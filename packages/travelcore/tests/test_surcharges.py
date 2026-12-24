"""Obavezne doplate: polja koja ne smeju da se podrazumevaju, zbir, i ono što treba pogledati."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from itertools import combinations, product
from typing import Any

import pytest
from pydantic import ValidationError

from travelcore.enums import Payable, ProductKind, SurchargeCode, SurchargeKind, SurchargeUnit
from travelcore.models import AccommodationIn, DepartureIn, OfferIn, SurchargeIn
from travelcore.surcharges import (
    Price,
    Totals,
    Unknown,
    UnknownReason,
    add_up,
    applied,
    per_room,
    says_included,
    surcharge_warnings,
)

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


# ------------------------------------------------------------------------------------- zbir

_RATES = {"EUR": Decimal("117.2"), "USD": Decimal("100")}
_U = SurchargeUnit


def _sum(
    *surcharges: SurchargeIn,
    departure: tuple[SurchargeIn, ...] = (),
    travellers: int = 3,
    nights: int = 10,
    rooms: int = 1,
) -> Totals:
    return add_up(
        applied(surcharges, departure),
        travellers=travellers,
        nights=nights,
        rooms=rooms,
        rates=_RATES,
    )


@pytest.mark.parametrize(
    ("unit", "travellers", "nights", "rooms", "total"),
    [
        # Dvoje odraslih i dete, 10 noći, jedna soba: tabela iz dizajna, odeljak 2.
        (_U.PER_PERSON, 3, 10, 1, 6),
        (_U.PER_PERSON_PER_NIGHT, 3, 10, 1, 60),
        (_U.PER_UNIT, 3, 10, 1, 2),
        (_U.PER_UNIT_PER_NIGHT, 3, 10, 1, 20),
        (_U.PER_BOOKING, 3, 10, 1, 2),
        # Petoro u dve sobe, 7 noći.
        (_U.PER_PERSON, 5, 7, 2, 10),
        (_U.PER_PERSON_PER_NIGHT, 5, 7, 2, 70),
        (_U.PER_UNIT, 5, 7, 2, 4),
        (_U.PER_UNIT_PER_NIGHT, 5, 7, 2, 28),
        (_U.PER_BOOKING, 5, 7, 2, 2),
    ],
)
def test_jedinica_odredjuje_sa_cim_se_mnozi(
    unit: SurchargeUnit, travellers: int, nights: int, rooms: int, total: int
) -> None:
    sums = _sum(
        _surcharge(unit=unit, amount=Decimal(2)), travellers=travellers, nights=nights, rooms=rooms
    )
    assert (sums.by_currency(), sums.unknown) == ({"EUR": Decimal(total)}, ())


def test_razlaganje_iz_dizajna() -> None:
    """Osnovna cena 600, avio-takse 100, boravišna 30 na licu mesta: 730, agenciji 700."""
    sums = _sum(
        _surcharge(name="Avio-takse", amount=Decimal(50)),
        _surcharge(
            name="Boravišna",
            code=SurchargeCode.TOURIST_TAX,
            unit=_U.PER_PERSON_PER_NIGHT,
            amount=Decimal("1.5"),
            payable=Payable.ON_SITE,
        ),
        travellers=2,
    )
    assert [(i.surcharge.name, i.amount) for i in sums.items] == [
        ("Avio-takse", Decimal(100)),
        ("Boravišna", Decimal(30)),
    ]
    assert sums.price(Decimal(600), "EUR", "EUR") == Price(
        Decimal(730), Decimal(700), Decimal(30), Decimal(0), "EUR"
    )


def test_doplata_za_koju_ne_pise_gde_se_placa_je_treci_deo() -> None:
    """Ulazi u ukupno, a ne pripisuje se ni agenciji ni licu mesta."""
    sums = _sum(
        _surcharge(name="Avio-takse", amount=Decimal(50)),
        _surcharge(name="Boravišna", amount=Decimal(15), payable=Payable.ON_SITE),
        _surcharge(name="Ekološka", amount=Decimal(20), payable=Payable.NOT_STATED),
        travellers=2,
    )
    assert sums.price(Decimal(600), "EUR", "EUR") == Price(
        Decimal(770), Decimal(700), Decimal(30), Decimal(40), "EUR"
    )


def test_tri_dela_uvek_daju_ukupno() -> None:
    """I kad se svaki deo preračunava i zaokružuje: 4.096 kombinacija od po tri iznosa."""
    cents = [Decimal(n) / 100 for n in range(1, 17)]
    for first, second, third in product(cents, repeat=3):
        price = _sum(
            _surcharge(name="A", currency="USD", amount=first),
            _surcharge(name="B", currency="USD", amount=second, payable=Payable.ON_SITE),
            _surcharge(name="C", currency="USD", amount=third, payable=Payable.NOT_STATED),
            travellers=1,
        ).price(Decimal(100), "EUR", "EUR")
        assert price.in_advance + price.on_site + price.not_stated == price.total
        assert price.in_advance >= 100


def test_opciona_doplata_ne_ulazi() -> None:
    assert _sum(_surcharge(kind=SurchargeKind.OPTIONAL)) == Totals((), (), _RATES)


@pytest.mark.parametrize(
    ("changes", "nights", "reason"),
    [
        ({"amount": None}, 10, UnknownReason.NO_AMOUNT),
        ({"currency": None}, 10, UnknownReason.NO_CURRENCY),
        ({"currency": "TND"}, 10, UnknownReason.NO_RATE),
        ({"unit": _U.PER_PERSON_PER_NIGHT}, 0, UnknownReason.NO_NIGHTS),
        ({"unit": _U.PER_UNIT_PER_NIGHT}, 0, UnknownReason.NO_NIGHTS),
    ],
)
def test_nepoznata_se_ispisuje_a_ostale_se_sabiraju(
    changes: dict[str, Any], nights: int, reason: UnknownReason
) -> None:
    unknown = _surcharge(name="Nepoznata", **changes)
    sums = _sum(unknown, _surcharge(name="Poznata", amount=Decimal(2)), nights=nights)
    # Kad nedostaje samo kurs, iznos za ceo sastav je poznat.
    amount = Decimal(15) if reason is UnknownReason.NO_RATE else None
    assert sums.unknown == (Unknown(unknown, reason, amount),)
    assert sums.by_currency() == {"EUR": Decimal(6)}


def test_doplata_za_jednu_sobu_je_samo_ono_sto_se_placa_po_sobi() -> None:
    surcharges = applied(
        [
            _surcharge(name="Po sobi", unit=_U.PER_UNIT, amount=Decimal(7)),
            _surcharge(name="Po sobi i noći", unit=_U.PER_UNIT_PER_NIGHT, amount=Decimal(2)),
            _surcharge(name="U dinarima", unit=_U.PER_UNIT, amount=Decimal(234), currency="RSD"),
            _surcharge(name="Bez kursa", unit=_U.PER_UNIT, currency="TND"),
            _surcharge(name="Bez iznosa", unit=_U.PER_UNIT, amount=None, currency=None),
            _surcharge(name="Po osobi"),
            _surcharge(name="Po rezervaciji", unit=_U.PER_BOOKING),
        ],
        [],
    )
    rates = {"EUR": Decimal(117)}
    assert per_room(surcharges, nights=10, rates=rates, currency="EUR") == Decimal(29)
    assert per_room(surcharges, nights=10, rates=rates, currency="RSD") == Decimal(29 * 117)


def test_nula_noci_ne_smeta_doplati_koja_se_ne_racuna_po_noci() -> None:
    sums = _sum(_surcharge(amount=Decimal(2)), nights=0)
    assert (sums.by_currency(), sums.unknown) == ({"EUR": Decimal(6)}, ())


@pytest.mark.parametrize("changes", [{}, {"currency": None}, {"currency": "TND"}])
def test_iznos_nula_je_poznat(changes: dict[str, Any]) -> None:
    sums = _sum(_surcharge(amount=Decimal(0), **changes))
    assert (sums.items, sums.unknown) == ((), ())


@pytest.mark.parametrize("wrong", [{"travellers": 0}, {"rooms": 0}, {"nights": -1}])
def test_nemoguc_sastav_je_greska(wrong: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="nemoguć sastav"):
        _sum(_surcharge(), **wrong)


# ----------------------------------------------------------------------------------- valuta


def test_u_istoj_valuti_nema_preracunavanja() -> None:
    sums = add_up(
        applied([_surcharge(currency="RSD", amount=Decimal(100))], []),
        travellers=2,
        nights=1,
        rooms=1,
        rates={},
    )
    assert sums.price(Decimal(1000), "RSD", "RSD").total == Decimal(1200)


def test_druga_valuta_se_preracunava_iz_nezaokruzenih_delova() -> None:
    sums = _sum(
        _surcharge(name="A", currency="USD", amount=Decimal("0.01")),
        _surcharge(name="B", currency="USD", amount=Decimal("0.02"), payable=Payable.ON_SITE),
        travellers=1,
    )
    assert sums.by_currency() == {"USD": Decimal("0.03")}
    # 10,004 + 0,0256 = 10,0296, od toga 0,0171 na licu mesta.
    price = sums.price(Decimal("10.004"), "EUR", "EUR")
    assert price == Price(
        Decimal("10.03"), Decimal("10.01"), Decimal("0.02"), Decimal("0.00"), "EUR"
    )
    assert sums.price(Decimal(10), "EUR", "RSD").total == Decimal("1175.00")


def test_zaokruzuje_se_jednom() -> None:
    """Tri doplate od po 0,004: svaka za sebe je nula, a zajedno su 0,01."""
    three = [_surcharge(name=n, amount=Decimal("0.004")) for n in "ABC"]
    price = _sum(*three, travellers=1).price(Decimal(100), "EUR", "EUR")
    assert price.total == Decimal("100.01")


def test_pola_se_zaokruzuje_navise() -> None:
    price = _sum(_surcharge(amount=Decimal("0.005")), travellers=1)
    assert price.price(Decimal(100), "EUR", "EUR").total == Decimal("100.01")


# ------------------------------------------------------------------------- ponuda i termin

_TAX = SurchargeCode.TOURIST_TAX
_AIR = SurchargeCode.TRANSPORT


def test_termin_zamenjuje_doplatu_istog_koda() -> None:
    sums = _sum(
        _surcharge(name="Taksa", code=_TAX, amount=Decimal(2)),
        _surcharge(name="Avio", code=_AIR, amount=Decimal(50)),
        departure=(_surcharge(name="Taksa u avgustu", code=_TAX, amount=Decimal(1)),),
        travellers=1,
    )
    assert sums.by_currency() == {"EUR": Decimal(51)}
    assert sums.unknown == ()


def test_kod_other_se_poredi_i_ime() -> None:
    offer = _surcharge(name="Čišćenje", amount=Decimal(20))
    same = _surcharge(name="ciscenje", amount=Decimal(30))
    other = _surcharge(name="Posteljina", amount=Decimal(5))
    assert _sum(offer, departure=(same,), travellers=1).by_currency() == {"EUR": Decimal(30)}
    assert _sum(offer, departure=(other,), travellers=1).by_currency() == {"EUR": Decimal(25)}


def test_opciona_doplata_termina_ne_zamenjuje_obaveznu() -> None:
    optional = _surcharge(code=_TAX, amount=Decimal(0), kind=SurchargeKind.OPTIONAL)
    sums = _sum(_surcharge(code=_TAX), departure=(optional,), travellers=1)
    assert sums.by_currency() == {"EUR": Decimal(5)}


def test_dve_razlicite_doplate_istog_koda_se_sabiraju() -> None:
    airports = [_surcharge(name="Avio", code=_AIR, amount=Decimal(n)) for n in (29, 21)]
    sums = _sum(*airports, travellers=1)
    assert (sums.by_currency(), sums.unknown) == ({"EUR": Decimal(50)}, ())


@pytest.mark.parametrize(
    ("offer", "departure", "total"),
    [
        # Ne zna se koju menja: 29 + 23 -> 25. Čitanja su 48 i 54, uzima se veće.
        ((29, 23), (25,), 54),
        ((23, 29), (25,), 54),
        ((29, 23, 10), (25, 5), 59),
        ((29, 23), (25, 5), 30),
    ],
)
def test_nejasna_zamena_ima_oznaku_i_nikad_manji_zbir(
    offer: tuple[int, ...], departure: tuple[int, ...], total: int
) -> None:
    def airports(amounts: tuple[int, ...]) -> list[SurchargeIn]:
        return [_surcharge(name=f"Avio {n}", code=_AIR, amount=Decimal(n)) for n in amounts]

    here = tuple(airports(departure))
    sums = _sum(*airports(offer), departure=here, travellers=1)
    assert sums.by_currency() == {"EUR": Decimal(total)}
    assert sums.unknown == tuple(Unknown(s, UnknownReason.AMBIGUOUS) for s in here)
    # Nijedno čitanje (bilo koje zamenjene doplate) ne daje više.
    readings = [
        sum(kept) + sum(departure)
        for kept in combinations(offer, max(0, len(offer) - len(departure)))
    ]
    assert total == max(readings)


@pytest.mark.parametrize(
    "different", [{"unit": _U.PER_UNIT}, {"currency": "USD"}, {"amount": None}]
)
def test_kad_ne_mogu_da_se_porede_ostaju_sve(different: dict[str, Any]) -> None:
    offer = [_surcharge(code=_AIR, name="A"), _surcharge(code=_AIR, name="B", **different)]
    here = _surcharge(code=_AIR, name="C")
    result = applied(offer, [here])
    assert result.surcharges == (*offer, here)
    assert result.ambiguous == (here,)


def test_potpuno_iste_su_jedna_i_broje_se() -> None:
    twice = [_surcharge(code=_AIR, raw_text="takse 29 €") for _ in range(3)]
    result = applied(twice, [])
    assert (len(result.surcharges), result.duplicates) == (1, 2)
    # Isti iznos, a drugi tekst: mogu biti dva aerodroma, pa se sabiraju.
    other = twice[0].model_copy(update={"raw_text": "takse Beograd 29 €"})
    assert applied([twice[0], other], []).duplicates == 0


def test_iste_doplate_nisu_nejasna_zamena() -> None:
    twice = [_surcharge(code=_AIR)] * 2
    here = _surcharge(code=_AIR, amount=Decimal(1))
    result = applied(twice, [here])
    assert (result.surcharges, result.ambiguous, result.duplicates) == ((here,), (), 1)


def test_iznos_bez_valute_je_upozorenje() -> None:
    """Upisuje se u valuti ponude, pa čovek treba da pogleda da li je to tačno."""
    offer = _offer(
        _surcharge(name="Bez valute", currency=None),
        _surcharge(name="Bez iznosa", currency=None, amount=None),
        _surcharge(name="Nula", currency=None, amount=Decimal(0)),
        _surcharge(name="Izlet", currency=None, kind=SurchargeKind.OPTIONAL),
        departure=(_surcharge(name="Na terminu", currency=None), _surcharge(name="Sve piše")),
    )
    assert surcharge_warnings(offer) == [
        f"doplata {name!r} nema valutu, upisuje se u valuti ponude (EUR)"
        for name in ("Bez valute", "Izlet", "Na terminu")
    ]


def test_ponavljanje_i_nejasna_zamena_su_upozorenja() -> None:
    first, second = (_surcharge(code=_AIR, name=n) for n in ("Beograd", "Niš"))
    here = _surcharge(code=_AIR, name="Povratna")
    assert surcharge_warnings(_offer(first, second, first, departure=(here, here))) == [
        "potpuno istih doplata na ponudi: 1, računa se jedna",
        "termin 2027-07-01: potpuno istih doplata: 1, računa se jedna",
        "termin 2027-07-01: ne zna se koju doplatu ponude menja Povratna",
    ]
    assert surcharge_warnings(_offer(first, second)) == []
