"""Ćelije sa ciframa koje nisu dale cenu i kolone bez termina se broje (ZADATAK 126).

Fixture se kvari na jednom mestu, pa se proverava broj. Celo putovanje, od pokvarene ćelije
do reda u dnevnom zbiru, je u `test_daily.py`.
"""

from __future__ import annotations

import pathlib
from datetime import date

import pytest
from travelcore.models import CellCounts

from travelscrape.adapters.oktopod import parse_hotel_page
from travelscrape.adapters.soleazur import parse_price_page
from travelscrape.core import cells

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
SOLEAZUR = (FIXTURES / "soleazur" / "display_prices.html").read_text(encoding="utf-8")
OKTOPOD = (FIXTURES / "oktopod" / "putovanje_vila_penny.html").read_text(encoding="utf-8")
_OKTOPOD_URL = "https://www.oktopod.rs/sr/putovanje/vila-penny/1"
_REFERENCE = date(2026, 6, 1)


def _soleazur(html: str) -> CellCounts:
    with cells.counting() as counts:
        parse_price_page(html)
    return counts


def _oktopod(html: str) -> CellCounts:
    with cells.counting() as counts:
        parse_hotel_page(html, _OKTOPOD_URL, reference=_REFERENCE)
    return counts


def _broken(html: str, old: str, new: str) -> str:
    assert html.count(old) == 1, old
    return html.replace(old, new)


def test_fixture_danas_nema_izgubljenih_celija() -> None:
    assert _soleazur(SOLEAZUR) == CellCounts(price_cells=13, columns=5)
    assert _oktopod(OKTOPOD) == CellCounts(price_cells=35, columns=10)


@pytest.mark.parametrize(
    ("old", "new", "unread", "read"),
    [
        pytest.param("<td>359€ (449€)</td>", "<td>359 din (449 din)</td>", 1, 12, id="dinar"),
        pytest.param("<td>359€ (449€)</td>", "<td>1.2.3€ (449€)</td>", 1, 12, id="nečitljiv"),
        pytest.param("<td>359€ (449€)</td>", "<td>359€ (1.2.3€)</td>", 1, 12, id="puna-cena"),
        pytest.param("<td>359€ (449€)</td>", "<td>35O€ (449€)</td>", 1, 12, id="slovo-o"),
        pytest.param("<td>359€ (449€)</td>", "<td>359€ (449€) / 400€</td>", 1, 12, id="višak"),
        pytest.param(
            "209€ (235€) / 275€ (305€)", "209 PLN (235€) / 275€ (305€)", 1, 12, id="zlot-deo"
        ),
        pytest.param(
            "<td>Studio 1/2</td><td>359€", "<td>Studio</td><td>359€", 2, 11, id="soba-preskočena"
        ),
    ],
)
def test_soleazur_broji_celiju_koja_nije_dala_cenu(
    old: str, new: str, unread: int, read: int
) -> None:
    counts = _soleazur(_broken(SOLEAZUR, old, new))
    assert (counts.unread_price_cells, counts.price_cells) == (unread, read)
    assert (counts.undated_columns, counts.columns) == (0, 5)


def test_soleazur_broji_kolonu_bez_termina() -> None:
    html = _broken(SOLEAZUR, "Termin boravka 22.08.-01.09.", "Termin boravka uskoro")
    counts = _soleazur(html)
    assert (counts.undated_columns, counts.columns) == (1, 4)
    # Ćelije te kolone nisu izgubljene kao cene: izgubljena je kolona.
    assert (counts.unread_price_cells, counts.price_cells) == (0, 10)


@pytest.mark.parametrize(
    ("old", "new", "unread", "read"),
    [
        pytest.param(
            "<td>2</td><td>170*</td><td>200</td>",
            "<td>2</td><td>170*</td><td>200 din</td>",
            1,
            34,
            id="dinar",
        ),
        pytest.param(
            "<td>2</td><td>170*</td><td>200</td>",
            "<td>2</td><td>170*</td><td>12-15</td>",
            1,
            34,
            id="nečitljiv",
        ),
        pytest.param(
            "<td>2</td><td>170*</td><td>200</td>",
            "<td>2</td><td>170*</td><td>20O</td>",
            1,
            34,
            id="slovo-o",
        ),
        pytest.param(
            "<td>1/2 STD RENOV*</td><td>-</td><td>2</td>",
            "<td>STD RENOV*</td><td>-</td><td>2</td>",
            5,
            30,
            id="soba-preskočena",
        ),
    ],
)
def test_oktopod_broji_celiju_koja_nije_dala_cenu(
    old: str, new: str, unread: int, read: int
) -> None:
    counts = _oktopod(_broken(OKTOPOD, old, new))
    assert (counts.unread_price_cells, counts.price_cells) == (unread, read)
    assert (counts.undated_columns, counts.columns) == (0, 10)


def test_oktopod_broji_kolonu_bez_termina() -> None:
    counts = _oktopod(_broken(OKTOPOD, "<td>30.05. 09.06.</td>", "<td>uskoro</td>"))
    assert (counts.undated_columns, counts.columns) == (1, 9)
    assert (counts.unread_price_cells, counts.price_cells) == (0, 31)


def test_oktopod_isti_termin_u_dve_tabele_nije_tisina(caplog: pytest.LogCaptureFixture) -> None:
    """Druga tabela (npr. sa drugom uslugom) ima iste termine: njene cene se ne uzimaju, ali se
    broje. Potpuno ista tabela nije gubitak."""
    start = OKTOPOD.index('<table class="CSSTableGenerator">')
    end = OKTOPOD.index("</table>", start) + len("</table>")
    table = OKTOPOD[start:end]
    assert _oktopod(OKTOPOD[:end] + table + OKTOPOD[end:]).unread_price_cells == 0
    assert caplog.records == []

    counts = _oktopod(OKTOPOD[:end] + _broken(table, "<td>200</td><td>265</td>",
                                              "<td>290</td><td>265</td>") + OKTOPOD[end:])
    assert (counts.unread_price_cells, counts.price_cells) == (1, 35 + 20 - 1)
    (record,) = caplog.records
    assert "termin 2026-05-30 do 2026-06-09 je u dve tabele" in record.getMessage()


def test_van_kruga_brojanje_ne_radi_nista() -> None:
    html = _broken(SOLEAZUR, "<td>359€ (449€)</td>", "<td>359 din</td>")
    assert parse_price_page(html) == parse_price_page(html)
    with cells.counting() as counts:
        pass
    assert counts == CellCounts()


# --- strana koja nije kao ostale ne sme da obori ceo krug (docs/design/prijem-v1.md)


@pytest.mark.parametrize("dates", ["28.08.-07.08.", "01.05.-01.09."], ids=["unazad", "predugo"])
def test_soleazur_nemoguc_termin_je_kolona_bez_termina(dates: str) -> None:
    html = _broken(SOLEAZUR, "Termin boravka 22.08.-01.09.", f"Termin boravka {dates}")
    html = html.replace("11 dana/10 noci<br>Termin boravka " + dates, "Termin boravka " + dates)
    counts = _soleazur(html)
    assert (counts.undated_columns, counts.columns) == (1, 4)


def test_oktopod_nemoguc_broj_nocenja_je_kolona_bez_termina() -> None:
    start = OKTOPOD.index("<td>10</td>")
    counts = _oktopod(OKTOPOD[:start] + "<td>100</td>" + OKTOPOD[start + len("<td>10</td>") :])
    assert (counts.undated_columns, counts.columns) == (1, 9)


def test_soleazur_soba_bez_objekta_se_broji_i_ne_ide_prethodnom_hotelu() -> None:
    """Red kome se ime objekta ne procita: njegove sobe bi dobio hotel iznad njega."""
    table = (
        "<h2>Hanioti leto 2026</h2><table><thead><tr><th>Objekat</th><th>Soba</th>"
        "<th>10 noci Termin boravka 01.07.-11.07. Sopstveni prevoz</th></tr></thead><tbody>"
        "<tr><td><h6>Vila Prva</h6></td><td>Studio 1/2</td><td>100€</td></tr>"
        "<tr><td><h6></h6></td><td>Studio 1/2</td><td>200€</td></tr>"
        "<tr><td>Studio 1/3</td><td>300€</td></tr></tbody></table>"
    )
    with cells.counting() as counts:
        offers = parse_price_page(table)
    amounts = [int(p.amount) for o in offers for d in o.departures for p in d.prices]
    assert amounts == [100]
    assert (counts.unread_price_cells, counts.price_cells) == (2, 1)
