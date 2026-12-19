"""Dubinski link soleazur ponude: samo iz `href`-a u cenovniku, nikad iz imena objekta.

Na sajtu se slug razlikuje od imena ("Vila Nicolas" je `/hoteli/vila-nikolas`), pa bi
pogađanje vodilo na nepostojeću ili tuđu stranicu.
"""

from __future__ import annotations

import logging

import pytest

from travelscrape.adapters.soleazur import parse_price_page

_PRICE_LIST = "https://soleazur.rs/lm/display_prices.php"
_DETAIL = "https://soleazur.rs/hoteli/zaharula-vila-lassi"


def _urls(link: str) -> list[str]:
    offers = parse_price_page(
        "<h2>Kefalonija leto 2026</h2><table><thead><tr><th>Objekat</th><th>Soba</th>"
        "<th>10 noci 28.08.-07.09. Sopstveni prevoz/Bus prevoz</th></tr></thead><tbody>"
        f'<tr><td rowspan="2"><h6>{link}</h6></td><td>Studio 1/2</td><td>100€ / 150€</td></tr>'
        "<tr><td>Studio 1/3</td><td>90€ / 140€</td></tr></tbody></table>"
    )
    assert len(offers) == 2  # sopstveni i bus
    return [offer.url for offer in offers]


@pytest.mark.parametrize(
    "href",
    [
        _DETAIL,
        "/hoteli/zaharula-vila-lassi",
        "../hoteli/zaharula-vila-lassi",
        "//soleazur.rs/hoteli/zaharula-vila-lassi",
        "  /hoteli/zaharula-vila-lassi  ",
    ],
)
def test_href_objekta_je_link_ponude(href: str) -> None:
    assert _urls(f'<a href="{href}">Vila Zaharula, Lassi</a>') == [_DETAIL] * 2


@pytest.mark.parametrize(
    "link",
    [
        "Vila Zaharula, Lassi",
        "<a>Vila Zaharula, Lassi</a>",
        "<a href>Vila Zaharula, Lassi</a>",
        '<a href="">Vila Zaharula, Lassi</a>',
        '<a href="#">Vila Zaharula, Lassi</a>',
    ],
)
def test_bez_hrefa_ostaje_cenovnik(link: str, caplog: pytest.LogCaptureFixture) -> None:
    assert _urls(link) == [_PRICE_LIST] * 2
    assert caplog.records == []


@pytest.mark.parametrize(
    "href",
    [
        "https://zlo.rs/hoteli/zaharula-vila-lassi",
        "//zlo.rs/x",
        "https://soleazur.rs.zlo.rs/x",
        "https://soleazur.rs@zlo.rs/x",
        # Browser čita `\` kao `/`, pa ovo otvara zlo.rs, a urlsplit vidi soleazur.rs.
        "https://zlo.rs\\@soleazur.rs/x",
        "javascript:alert(1)",
        "mailto:info@soleazur.rs",
        "https://[",
    ],
)
def test_tudji_ili_neispravan_href_se_odbija(href: str, caplog: pytest.LogCaptureFixture) -> None:
    assert _urls(f'<a href="{href}">Vila Zaharula, Lassi</a>') == [_PRICE_LIST] * 2
    (record,) = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert "soleazur-grcka" in record.getMessage()
    assert repr(href) in record.getMessage()


def test_svaki_objekat_ima_svoj_link() -> None:
    offers = parse_price_page(
        "<h2>Kefalonija leto 2026</h2><table><thead><tr><th>Objekat</th><th>Soba</th>"
        "<th>10 noci 28.08.-07.09. Sopstveni prevoz</th></tr></thead><tbody>"
        '<tr><td><a href="/hoteli/vila-nikolas">Vila Nicolas</a></td><td>1/2</td><td>100€</td></tr>'
        "<tr><td>Vila Eleanna</td><td>1/2</td><td>120€</td></tr></tbody></table>"
    )
    assert [o.url for o in offers] == ["https://soleazur.rs/hoteli/vila-nikolas", _PRICE_LIST]
