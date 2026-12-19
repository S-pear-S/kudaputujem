"""Tačnost cene u adapterima: isti zapis mora da da isti iznos na svakom izvoru.

Cena se proverava kroz javni parser stranice, ne kroz pomoćne funkcije, pa test važi i
kad se unutrašnjost adaptera promeni.
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal

import pytest
from travelcore.enums import TransportType
from travelcore.models import OfferIn, PriceIn

from travelscrape.adapters.oktopod import parse_hotel_page
from travelscrape.adapters.soleazur import parse_price_page

_OKTOPOD_URL = "https://www.oktopod.rs/sr/putovanje/vila-test-hanioti/1"

_PRICE_MATRIX = [
    ("1.234", Decimal("1234")),
    ("1,234", Decimal("1234")),
    ("1.234,50", Decimal("1234.50")),
    ("1234,50", Decimal("1234.50")),
    ("1 234", Decimal("1234")),
    ("1.234 EUR", Decimal("1234")),
    ("EUR 1.234,50", Decimal("1234.50")),
]


def _soleazur(cell: str) -> list[OfferIn]:
    return parse_price_page(
        "<h2>Neos Marmaras leto 2026</h2><table><thead><tr><th>Objekat</th><th>Soba</th>"
        "<th>11 dana/10 noci Termin boravka 28.08.-07.09. Sopstveni prevoz</th></tr></thead>"
        f"<tbody><tr><td><h6>Vila Test</h6></td><td>Studio 1/2</td><td>{cell}</td></tr>"
        "</tbody></table>"
    )


def _oktopod(cell: str) -> list[OfferIn]:
    return parse_hotel_page(
        "<html><head><title>VILA TEST / HANIOTI — Oktopod Travel</title></head><body>"
        '<table class="CSSTableGenerator"><tr><td colspan="4">autobuski prevoz</td></tr>'
        "<tr><td>Struktura</td><td>Pomocni</td><td>Plativih</td><td>PERIOD</td></tr>"
        "<tr><td>10</td></tr><tr><td>20.08. 30.08.</td></tr>"
        f"<tr><td>1/2 STD</td><td>-</td><td>2</td><td>{cell}</td></tr></table></body></html>",
        _OKTOPOD_URL,
        reference=date(2026, 8, 16),
    )


_PARSERS = [pytest.param(_soleazur, id="soleazur"), pytest.param(_oktopod, id="oktopod")]


def _prices(offers: list[OfferIn]) -> list[PriceIn]:
    return [p for o in offers for d in o.departures for p in d.prices]


@pytest.mark.parametrize("parse", _PARSERS)
@pytest.mark.parametrize(("cell", "expected"), _PRICE_MATRIX)
def test_isti_zapis_daje_isti_iznos(parse, cell: str, expected: Decimal) -> None:
    assert [p.amount for p in _prices(parse(cell))] == [expected]


def test_soleazur_hiljade_u_akcijskoj_i_punoj_ceni() -> None:
    (price,) = _prices(_soleazur("1.234€ (1.500,50€)"))
    assert price.amount == Decimal("1234")
    assert price.original_amount == Decimal("1500.50")
    assert price.is_promo is True


@pytest.mark.parametrize("parse", _PARSERS)
def test_cena_koja_lici_na_godinu_se_ne_gubi(parse) -> None:
    assert [p.amount for p in _prices(parse("1.950 €"))] == [Decimal("1950")]


@pytest.mark.parametrize(
    ("parse", "source"),
    [
        pytest.param(_soleazur, "soleazur-grcka", id="soleazur"),
        pytest.param(_oktopod, "oktopod-grcka", id="oktopod"),
    ],
)
@pytest.mark.parametrize("cell", ["1.23.4", "349 - 599 €", "24.500 din", "0 €"])
def test_necitljiva_cena_se_prijavljuje(parse, source: str, cell: str, caplog) -> None:
    with caplog.at_level(logging.WARNING):
        offers = parse(cell)
    assert _prices(offers) == []
    (record,) = caplog.records
    assert record.levelno == logging.WARNING
    assert source in record.getMessage()
    assert repr(cell) in record.getMessage()


@pytest.mark.parametrize(
    ("parse", "cell"),
    [(_soleazur, "/"), (_soleazur, ""), (_soleazur, "x€ (x€)"), (_oktopod, "-"), (_oktopod, "")],
)
def test_prazna_celija_nije_greska(parse, cell: str, caplog) -> None:
    assert _prices(parse(cell)) == []
    assert caplog.records == []


def test_soleazur_necitljiva_kolona_ne_pomera_cene() -> None:
    """Srednja kolona nema termin. Cene ostalih ostaju na svojim datumima, i u redu
    nastavka, gde broj ćelija odlučuje da li red počinje imenom objekta."""
    offers = parse_price_page(
        "<h2>Neos Marmaras leto 2026</h2><table><thead><tr><th>Objekat</th><th>Soba</th>"
        "<th>10 noci 08.08.-18.08. Sopstveni prevoz</th>"
        "<th>termin po dogovoru Sopstveni prevoz</th>"
        "<th>10 noci 28.08.-07.09. Sopstveni prevoz</th></tr></thead><tbody>"
        '<tr><td rowspan="2"><h6>Vila Test</h6></td><td>Studio 1/2</td>'
        "<td>100€</td><td>200€</td><td>300€</td></tr>"
        "<tr><td>Studio 1/3</td><td>110€</td><td>210€</td><td>310€</td></tr>"
        "</tbody></table>"
    )
    (offer,) = offers
    assert offer.transport_type is TransportType.OWN
    assert {
        (d.start_date, p.room_code): p.amount for d in offer.departures for p in d.prices
    } == {
        (date(2026, 8, 8), "1/2"): Decimal("100"),
        (date(2026, 8, 8), "1/3"): Decimal("110"),
        (date(2026, 8, 28), "1/2"): Decimal("300"),
        (date(2026, 8, 28), "1/3"): Decimal("310"),
    }


def _warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


def test_soleazur_visak_cena_u_celiji_se_prijavljuje(caplog) -> None:
    """Zaglavlje ima jedan prevoz, ćelija dve cene: ne zna se čija je druga."""
    offers = _soleazur("209€ / 275€")
    assert [o.transport_type for o in offers] == [TransportType.OWN]  # "prevoz" nije voz
    assert [p.amount for p in _prices(offers)] == [Decimal("209")]
    (message,) = _warnings(caplog)
    assert "soleazur-grcka" in message
    assert "2026-08-28" in message
    assert repr("209€ / 275€") in message


@pytest.mark.parametrize("cell", ["209€ /", "209€ / x€", "209€ / /"])
def test_soleazur_visak_bez_cene_nije_greska(cell: str, caplog) -> None:
    assert len(_prices(_soleazur(cell))) == 1
    assert _warnings(caplog) == []


@pytest.mark.parametrize("header", ["termin po dogovoru Sopstveni prevoz", "31.02.-05.03.", ""])
def test_soleazur_kolona_bez_termina_se_prijavljuje(header: str, caplog) -> None:
    parse_price_page(
        "<h2>Neos Marmaras leto 2026</h2><table><thead><tr><th>Objekat</th><th>Soba</th>"
        f"<th>10 noci 08.08.-18.08. Sopstveni prevoz</th><th>{header}</th></tr></thead>"
        "<tbody><tr><td>Vila Test</td><td>1/2</td><td>100€</td><td>200€</td></tr>"
        "</tbody></table>"
    )
    (message,) = _warnings(caplog)
    assert "soleazur-grcka" in message
    assert repr(header) in message


@pytest.mark.parametrize(
    ("nights", "dates"), [("10", "po dogovoru"), ("deset", "20.08. 30.08.")]
)
def test_oktopod_kolona_bez_termina_se_prijavljuje(nights: str, dates: str, caplog) -> None:
    offers = parse_hotel_page(
        "<html><head><title>VILA TEST / HANIOTI — Oktopod Travel</title></head><body>"
        '<table class="CSSTableGenerator"><tr><td>autobuski prevoz</td></tr>'
        "<tr><td>Struktura</td></tr>"
        f"<tr><td>10</td><td>{nights}</td></tr>"
        f"<tr><td>01.08. 11.08.</td><td>{dates}</td></tr>"
        "<tr><td>1/2 STD</td><td>-</td><td>2</td><td>200</td><td>300</td></tr>"
        "</table></body></html>",
        _OKTOPOD_URL,
        reference=date(2026, 7, 16),
    )
    assert [p.amount for p in _prices(offers)] == [Decimal("200")]
    (message,) = _warnings(caplog)
    assert "oktopod-grcka" in message
    assert dates in message and nights in message
