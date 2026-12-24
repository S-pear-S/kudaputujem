"""Testovi normalizacije. Svaki primer je stvarni oblik viđen na srpskim sajtovima."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from travelcore.enums import BoardType, TransportType
from travelcore.normalize.board import parse_board
from travelcore.normalize.dates import parse_date, parse_date_range, parse_duration
from travelcore.normalize.money import (
    PriceParseError,
    detect_currency,
    parse_amount,
    parse_price_cell,
)
from travelcore.normalize.rooms import parse_child_ages, parse_room_code
from travelcore.normalize.text import (
    canonical_accommodation_name,
    from_cyrillic,
    normalize,
    slugify,
    strip_stars,
)
from travelcore.normalize.transport import parse_transport, parse_transport_options

# ---------------------------------------------------------------- text


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Čačak", "cacak"),
        ("Đerdap", "djerdap"),
        ("Vrnjačka Banja", "vrnjacka banja"),
        ("HOTEL  Porto   Matina", "hotel porto matina"),
        ("Sitonija-Halkidiki", "sitonija halkidiki"),
        ("Београд", "beograd"),
        ("Нови Сад", "novi sad"),
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert normalize(raw) == expected


def test_from_cyrillic_keeps_case() -> None:
    assert from_cyrillic("Ниш") == "Nis"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Vrnjačka Banja", "vrnjacka-banja"),
        ("Šarm el Šeik", "sarm-el-seik"),
        ("1/2 + 1", "1-2-1"),
    ],
)
def test_slugify(raw: str, expected: str) -> None:
    assert slugify(raw) == expected


@pytest.mark.parametrize(
    ("raw", "name", "stars"),
    [
        ("Hotel Porto Matina 3*", "Hotel Porto Matina", 3.0),
        ("Blue Sea 4*+", "Blue Sea", 4.5),
        ("Sunrise Resort *****", "Sunrise Resort", 5.0),
        ("Vila Marija", "Vila Marija", None),
        ("Apollo Beach 4 zvezdice", "Apollo Beach", 4.0),
    ],
)
def test_strip_stars(raw: str, name: str, stars: float | None) -> None:
    assert strip_stars(raw) == (name, stars)


def test_canonical_accommodation_name_matches_across_sites() -> None:
    a = canonical_accommodation_name("Hotel Porto Matina 3*")
    b = canonical_accommodation_name("PORTO MATINA HOTEL")
    c = canonical_accommodation_name("porto matina")
    assert a == b == c == "porto matina"


# ---------------------------------------------------------------- money


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.234,00", Decimal("1234.00")),
        ("1,234.00", Decimal("1234.00")),
        ("1.234", Decimal("1234")),
        ("199", Decimal("199")),
        ("199,50", Decimal("199.50")),
        ("24.500", Decimal("24500")),
        ("1 234,56", Decimal("1234.56")),
    ],
)
def test_parse_amount(raw: str, expected: Decimal) -> None:
    assert parse_amount(raw) == expected


@pytest.mark.parametrize(
    ("raw", "amount", "currency"),
    [
        ("1.234", Decimal("1234"), "EUR"),
        ("1,234.50 €", Decimal("1234.50"), "EUR"),
        ("1.234.567,5", Decimal("1234567.5"), "EUR"),
        ("1\xa0234", Decimal("1234"), "EUR"),
        ("24 500 din", Decimal("24500"), "RSD"),
        ("1.234,-", Decimal("1234"), "EUR"),
        ("od 199 €", Decimal("199"), "EUR"),
        ("1950", Decimal("1950"), "EUR"),  # u ćeliji je to cena, a ne godina
    ],
)
def test_parse_price_cell(raw: str, amount: Decimal, currency: str) -> None:
    money = parse_price_cell(raw)
    assert money is not None
    assert (money.amount, money.currency) == (amount, currency)


@pytest.mark.parametrize("raw", ["", "-", "/", "x€", "na upit"])
def test_parse_price_cell_without_digits(raw: str) -> None:
    assert parse_price_cell(raw) is None


@pytest.mark.parametrize("raw", ["1.23.4", "1.2345", "349 - 599", "200 300", "3 noci 209€", "0"])
def test_parse_price_cell_refuses_to_guess(raw: str) -> None:
    with pytest.raises(PriceParseError):
        parse_price_cell(raw)


def test_detect_currency_default() -> None:
    assert detect_currency("349") == "EUR"
    assert detect_currency("349 dinara") == "RSD"


# Valuta iz ćelije (ZADATAK 124): oznaka važi samo kao cela reč ili simbol. Golo "e" važi samo
# neposredno uz broj ("250e", "250 e"), a ne kao slovo u reči ("cena", "Neto", "noćenja").
@pytest.mark.parametrize(
    ("raw", "default", "amount", "currency"),
    [
        ("cena 300$", "EUR", "300", "USD"),
        ("Neto 24500", "RSD", "24500", "RSD"),
        ("Cena 24.500", "RSD", "24500", "RSD"),
        ("250e", "RSD", "250", "EUR"),
        ("250 e", "RSD", "250", "EUR"),
        ("250 E*", "RSD", "250", "EUR"),
        ("250e/os", "RSD", "250", "EUR"),
        ("250 €*", "RSD", "250", "EUR"),
        ("€ 250", "RSD", "250", "EUR"),
        ("250 EUR po osobi", "RSD", "250", "EUR"),
        ("250 evra", "RSD", "250", "EUR"),
        ("250 KM", "EUR", "250", "BAM"),
        ("24.500 din.", "EUR", "24500", "RSD"),
        ("24.500 dinara po osobi", "EUR", "24500", "RSD"),
        ("24.500 RSD", "EUR", "24500", "RSD"),
        ("24.500 дин.", "EUR", "24500", "RSD"),
        ("24.500 динара", "EUR", "24500", "RSD"),
        ("250 евра", "RSD", "250", "EUR"),
        ("€ 250 EUR", "RSD", "250", "EUR"),  # ista valuta dva puta
        ("od 199", "RSD", "199", "RSD"),
    ],
)
def test_parse_price_cell_valuta(raw: str, default: str, amount: str, currency: str) -> None:
    money = parse_price_cell(raw, default)
    assert money is not None
    assert (str(money.amount), money.currency) == (amount, currency)


@pytest.mark.parametrize(
    "raw",
    [
        "300 €/$",  # dve valute
        "300 EUR ili 24.500",  # dva broja
        "300 € (KM)",  # dve valute
        "300 ₺",  # simbol valute koji ne znamo
        "300 ¥",
        "₹ 300",
        "250 dinara/€",
    ],
)
def test_parse_price_cell_ne_pogadja_valutu(raw: str) -> None:
    with pytest.raises(PriceParseError):
        parse_price_cell(raw, "RSD")


@pytest.mark.parametrize(
    "raw",
    [
        "300 PLN",
        "300 HUF",
        "300 TL",
        "300 kn",
        "300 zł",
        "300 zl",
        "300 Ft",
        "300 den",
        "300 лв",
        "300 ден",
        "300 CZK",
        "300 RON",
        "300 BGN",
        "300 MKD",
        "300 TRY",
        "300 Lei",
        "od 300 Kč",
    ],
)
def test_strana_valuta_slovima_nije_valuta_izvora(raw: str) -> None:
    """Oznaka strane valute koju ne citamo ne postaje tiho valuta izvora (PORUKA 112)."""
    with pytest.raises(PriceParseError):
        parse_price_cell(raw, "EUR")


@pytest.mark.parametrize(
    ("raw", "currency"),
    [
        ("od 300", "RSD"),
        ("Neto 300", "RSD"),
        ("300 po osobi", "RSD"),
        ("Cena 300 (all inclusive)", "RSD"),  # "all" je i oznaka leka, ali ovde je obicna rec
        ("300 дин", "RSD"),
        ("300е", "EUR"),  # noqa: RUF001 - cirilicno e (U+0435) uz broj je evro
        ("300 Е", "EUR"),  # noqa: RUF001
    ],
)
def test_obicne_reci_prolaze_a_cirilicno_e_je_evro(raw: str, currency: str) -> None:
    money = parse_price_cell(raw, "RSD")
    assert money is not None
    assert (str(money.amount), money.currency) == ("300", currency)


def test_den_nije_dinar() -> None:
    """Dinar se ne pise "den", pa je i "den." strana valuta (denar)."""
    with pytest.raises(PriceParseError):
        parse_price_cell("300 den.", "RSD")


# Slovo umesto cifre (ZADATAK 131): "20O" nije 20 evra nego pogrešno ukucan broj.
@pytest.mark.parametrize(
    "raw",
    [
        "20O",
        "20o",
        "15O€",
        "od 15O €",
        "l50",
        "I50",
        "O50",
        "20l*",
        "1O0",
        "1OO",
        "150о",  # noqa: RUF001 - cirilicno o (U+043E)
        "15О €",  # noqa: RUF001 - cirilicno O (U+041E)
        "1.OOO €",  # bez provere 1 EUR
        "1 OOO €",  # bez provere 1 EUR
        "15,OO €",
        "l.234 €",
    ],
)
def test_slovo_umesto_cifre_nije_cena(raw: str) -> None:
    with pytest.raises(PriceParseError):
        parse_price_cell(raw)


@pytest.mark.parametrize(
    ("raw", "amount", "currency"),
    [
        ("250e", "250", "EUR"),
        ("200din", "200", "RSD"),
        ("300EUR", "300", "EUR"),
        ("od200", "200", "EUR"),
        ("do200", "200", "EUR"),  # "o" je kraj reči
        ("250€/os", "250", "EUR"),
        ("250osoba", "250", "EUR"),  # "o" je početak reči
        ("250 odrasli", "250", "EUR"),
        ("250 o", "250", "EUR"),
        ("300*", "300", "EUR"),
    ],
)
def test_slovo_iz_reci_uz_broj_ne_smeta(raw: str, amount: str, currency: str) -> None:
    money = parse_price_cell(raw)
    assert money is not None
    assert (str(money.amount), money.currency) == (amount, currency)


# ---------------------------------------------------------------- board


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("polupansion", BoardType.HB),
        ("Polu pansion", BoardType.HB),
        ("PP", BoardType.HB),
        ("HB", BoardType.HB),
        ("pun pansion", BoardType.FB),
        ("PU", BoardType.FB),
        ("noćenje sa doručkom", BoardType.BB),
        ("ND", BoardType.BB),
        ("bed & breakfast", BoardType.BB),
        ("ALL INCLUSIVE", BoardType.AI),
        ("all in", BoardType.AI),
        ("ULTRA ALL INCLUSIVE", BoardType.UAI),
        ("UAI", BoardType.UAI),
        ("najam", BoardType.RO),
        ("bez ishrane", BoardType.RO),
        ("samo smeštaj", BoardType.RO),
        ("", BoardType.NONE),
        ("nešto deseto", BoardType.NONE),
    ],
)
def test_parse_board(raw: str, expected: BoardType) -> None:
    assert parse_board(raw) is expected


def test_uai_wins_over_ai() -> None:
    assert parse_board("Ultra All Inclusive") is BoardType.UAI


# ---------------------------------------------------------------- transport


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("autobusom", TransportType.BUS),
        ("Autobuski prevoz", TransportType.BUS),
        ("avionom", TransportType.PLANE),
        ("čarter let", TransportType.PLANE),
        ("sopstveni prevoz", TransportType.OWN),
        ("svojim prevozom", TransportType.OWN),
        ("bez prevoza", TransportType.OWN),
        ("kombi", TransportType.MINIVAN),
        ("vozom", TransportType.TRAIN),
        ("", TransportType.NONE),
    ],
)
def test_parse_transport(raw: str, expected: TransportType) -> None:
    assert parse_transport(raw) is expected


def test_parse_transport_options_multiple() -> None:
    options = parse_transport_options("autobusom ili sopstvenim prevozom")
    assert set(options) == {TransportType.BUS, TransportType.OWN}


# ---------------------------------------------------------------- rooms


@pytest.mark.parametrize(
    ("raw", "adults", "extra", "is_unit"),
    [
        ("1/1", 1, 0, False),
        ("1/2", 2, 0, False),
        ("1/2+1", 2, 1, False),
        ("1/2 + 2", 2, 2, False),
        ("1/3", 3, 0, False),
        ("1/4", 4, 0, False),
        ("dvokrevetna soba", 2, 0, False),
        ("trokrevetna", 3, 0, False),
        ("A2/4", 2, 2, True),
        ("SU 2/4", 2, 2, True),
        ("apartman 2+2", 2, 2, True),
    ],
)
def test_parse_room_code(raw: str, adults: int, extra: int, is_unit: bool) -> None:
    cap = parse_room_code(raw)
    assert (cap.adults, cap.extra, cap.is_unit) == (adults, extra, is_unit)
    assert cap.confident


def test_parse_room_code_unknown_is_flagged() -> None:
    cap = parse_room_code("soba sa pogledom na more")
    assert not cap.confident
    assert cap.adults == 2


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("dete do 12 godina", [(0, 11)]),
        # "2-N" se čita kao "do N": dete koje je navršilo N nije dete (PORUKA 063, ADR 0006 t. 32).
        ("deca 2-11", [(2, 10)]),
        ("dete od 2 do 6 godina", [(2, 5)]),
        ("beba do 2 god", [(0, 1)]),
        ("0-2", [(0, 1)]),
        ("odrasla osoba", []),
        # Ranije 2 do 12, dok je "do 12" davalo 11.
        ("deca od 2 do 12 godina", [(2, 11)]),
        ("deca od 2 god. do 12 god.", [(2, 11)]),
        ("Dete 2-12 god.", [(2, 11)]),
        # Ranije ništa.
        ("Deca do navršenih 12 godina", [(0, 11)]),
        ("Prvo dete 2.00-9.99: 339", [(2, 9)]),
        ("dete 2,00-11,99", [(2, 11)]),
        ("dete 2.00-10.00", [(2, 9)]),
        ("deca 2\u201311", [(2, 10)]),
        ("Dete na pomoćnom ležaju do 12 godina", [(0, 11)]),
        ("Деца до 12 година", [(0, 11)]),
        # Ranije samo prvo pravilo.
        ("Deca 0-2 besplatno, deca 2-12 50%", [(0, 1), (2, 11)]),
        ("Deca do 2 god. besplatno, od 2 do 12 god. 50%", [(0, 1), (2, 11)]),
        ("Deca 0-2 besplatno, 2-12 popust 50%", [(0, 1), (2, 11)]),
        ("Beba besplatno, dete 2-11 199€", [(0, 1), (2, 10)]),
        # Cifre koje nisu uzrast.
        ("deca popust do 10%", []),
        ("deca popust 10-15%", []),
        ("dete do 10.06.", []),
        ("dete 01.06-10.06", []),
        ("dete 01.06.-10.06.", []),
        ("deca plaćaju za 2-7 noći", []),
        ("dete do 15 EUR", []),
        ("dete u sobi 1/2+1", []),
        ("decembar do 12", []),
        ("Deca do 12 godina 50%, za boravak 7-10", [(0, 11)]),
    ],
)
def test_parse_child_ages(raw: str, expected: list[tuple[int, int]]) -> None:
    assert [(rule.age_from, rule.age_to) for rule in parse_child_ages(raw)] == expected


@pytest.mark.parametrize(
    ("raw", "written"),
    [
        # Napisana granica ide uz pravilo, da izvor sa drugim pravilom (INCLUSIVE) dobije N.
        ("dete do 12 godina", [12]),
        ("Dete 2-12 god.", [12]),
        ("dete 2.00-10.00", [10]),
        # ",99" je doslovno, a granicu dodira određuje sledeće pravilo: tu izvor ništa ne menja.
        ("dete 2,00-11,99", [None]),
        ("Deca 0-2 besplatno, deca 2-12 50%", [None, 12]),
        ("Beba besplatno, dete 2-11 199€", [None, 11]),
    ],
)
def test_napisana_gornja_granica(raw: str, written: list[int | None]) -> None:
    assert [rule.written_to for rule in parse_child_ages(raw)] == written


def test_dete_od_tacno_12_nije_dete_po_cenovniku_2_12() -> None:
    (rule,) = parse_child_ages("Dete 2-12 god. 50%")
    assert not rule.age_from <= 12 <= rule.age_to
    assert rule.age_from <= 11 <= rule.age_to


def test_parse_child_ages_keeps_the_text_of_each_rule() -> None:
    """Cena se čita iz dela teksta koji pripada pravilu, da se popust ne pripiše drugom."""
    rules = parse_child_ages("Prvo dete 2-8 god. 100€, drugo dete 2-8 god. 50%")
    assert [rule.text for rule in rules] == [
        "prvo dete 2-8 god. 100 eur",
        "drugo dete 2-8 god. 50%",
    ]


# ---------------------------------------------------------------- dates

REF = date(2026, 5, 1)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("15.07.2026.", date(2026, 7, 15)),
        ("15.07.2026", date(2026, 7, 15)),
        ("15/07/2026", date(2026, 7, 15)),
        ("2026-07-15", date(2026, 7, 15)),
        ("15. jul 2026.", date(2026, 7, 15)),
        ("15. jul", date(2026, 7, 15)),
        ("15.7.26", date(2026, 7, 15)),
    ],
)
def test_parse_date(raw: str, expected: date) -> None:
    assert parse_date(raw, reference=REF) == expected


def test_parse_date_without_year_rolls_forward() -> None:
    # 15. januar je više od 60 dana pre 1. maja 2026 -> mora biti januar 2027.
    assert parse_date("15. januar", reference=REF) == date(2027, 1, 15)


@pytest.mark.parametrize(
    ("raw", "start", "end"),
    [
        ("10.06. - 17.06.2026.", date(2026, 6, 10), date(2026, 6, 17)),
        ("01.07-08.07.2026", date(2026, 7, 1), date(2026, 7, 8)),
        ("2026-07-01 do 2026-07-08", date(2026, 7, 1), date(2026, 7, 8)),
    ],
)
def test_parse_date_range(raw: str, start: date, end: date) -> None:
    assert parse_date_range(raw, reference=REF) == (start, end)


def test_parse_date_range_over_new_year() -> None:
    result = parse_date_range("28.12. - 04.01.2027.", reference=date(2026, 11, 1))
    assert result == (date(2026, 12, 28), date(2027, 1, 4))


@pytest.mark.parametrize(
    ("raw", "days", "nights"),
    [
        ("10 dana / 7 noćenja", 10, 7),
        ("7 noćenja", 8, 7),
        ("4 dana", 4, 3),
        ("bez podataka", None, None),
    ],
)
def test_parse_duration(raw: str, days: int | None, nights: int | None) -> None:
    assert parse_duration(raw) == (days, nights)
