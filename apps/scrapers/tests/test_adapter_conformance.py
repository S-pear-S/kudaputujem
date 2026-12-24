"""Usaglašenost adaptera: ista pravila za svaki adapter, nad fixture-ima snimljenim sa sajta.

Adapter se pokreće ceo (`scrape`), sa lažnim dohvatanjem koje vraća fixture za poznatu adresu.
Novi adapter mora ovde da dobije svoj slučaj, inače test pada (`test_svaki_adapter_ima_slucaj`).
Bez živog skrepovanja: nijedan zahtev ne ide na mrežu.
"""

from __future__ import annotations

import asyncio
import pathlib
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import cast
from urllib.parse import urlsplit

import pytest
from travelcore.models import CellCounts, OfferIn

from travelscrape.adapters import oktopod, soleazur
from travelscrape.core import cells, registry
from travelscrape.core.adapter import BaseAdapter
from travelscrape.core.fetch import HttpFetcher

_FIXTURES = pathlib.Path(__file__).parent / "fixtures"
_OKTOPOD_PAGE = "https://www.oktopod.rs/sr/putovanje/vila-penny-hanioti/1"

#: Najveći iznos koji prihvatamo za jednu cenu; veći je skoro sigurno pogrešno pročitan broj.
_MAX_AMOUNT = Decimal("20000")
_CURRENCIES = {"EUR", "RSD"}


@dataclass(frozen=True)
class _Page:
    text: str


class _FixtureFetcher:
    """Vraća fixture za adresu iz slučaja; nepoznata adresa je greška testa, ne mreža."""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.requested: list[str] = []

    async def get(self, url: str) -> _Page:
        self.requested.append(url)
        if url not in self.pages:
            raise AssertionError(f"adapter traži adresu bez fixture-a: {url}")
        return _Page(self.pages[url])

    async def get_page(self, url: str) -> _Page | None:
        return await self.get(url)


def _read(*parts: str) -> str:
    return _FIXTURES.joinpath(*parts).read_text(encoding="utf-8")


#: source_slug -> stranice koje adapter dohvata, sa sadržajem.
_CASES: dict[str, dict[str, str]] = {
    oktopod.OktopodAdapter.source_slug: {
        oktopod._SITEMAP_URL: f"<urlset><url><loc>{_OKTOPOD_PAGE}</loc></url></urlset>",
        _OKTOPOD_PAGE: _read("oktopod", "putovanje_vila_penny.html"),
    },
    soleazur.SoleAzurAdapter.source_slug: {
        soleazur._PRICES_URL: _read("soleazur", "display_prices.html"),
    },
}


#: source_slug -> (strana, ćelija sa cenom, ista ćelija sa cenom koja ne može da se pročita).
_SPOILED: dict[str, tuple[str, str, str]] = {
    oktopod.OktopodAdapter.source_slug: (
        _OKTOPOD_PAGE,
        "<td>2</td><td>170*</td><td>200</td>",
        "<td>2</td><td>170*</td><td>20O</td>",
    ),
    soleazur.SoleAzurAdapter.source_slug: (
        soleazur._PRICES_URL,
        "<td>359€ (449€)</td>",
        "<td>35O€ (449€)</td>",
    ),
}


async def _collect(adapter: BaseAdapter, fetcher: _FixtureFetcher) -> list[OfferIn]:
    return [offer async for offer in adapter.scrape(cast(HttpFetcher, fetcher))]


def _scrape(slug: str) -> tuple[BaseAdapter, list[OfferIn]]:
    adapter = registry.get(slug)
    return adapter, asyncio.run(_collect(adapter, _FixtureFetcher(_CASES[slug])))


@pytest.fixture(scope="module", params=sorted(_CASES))
def scraped(request: pytest.FixtureRequest) -> tuple[BaseAdapter, list[OfferIn]]:
    return _scrape(cast(str, request.param))


def test_svaki_adapter_ima_slucaj() -> None:
    assert sorted(_CASES) == registry.list_sources()
    assert sorted(_SPOILED) == registry.list_sources()


@pytest.mark.parametrize("slug", sorted(_SPOILED))
def test_izgubljena_cena_se_broji(slug: str) -> None:
    """Adapter koji ne zove `core/cells.py` gubi cene bez traga: krug ostaje OK (pravilo 5)."""
    url, cell, unreadable = _SPOILED[slug]
    page = _CASES[slug][url]
    assert page.count(cell) == 1
    counts = _counts(slug, _CASES[slug])
    spoiled = _counts(slug, {**_CASES[slug], url: page.replace(cell, unreadable)})
    assert (counts.price_cells > 0, counts.unread_price_cells) == (True, 0)
    assert spoiled.unread_price_cells == 1
    assert spoiled.price_cells == counts.price_cells - 1


def _counts(slug: str, pages: dict[str, str]) -> CellCounts:
    with cells.counting() as counts:
        asyncio.run(_collect(registry.get(slug), _FixtureFetcher(pages)))
    return counts


def test_daje_ponude_sa_cenama(scraped: tuple[BaseAdapter, list[OfferIn]]) -> None:
    _, offers = scraped
    assert offers
    for offer in offers:
        assert offer.departures, offer.external_id
        assert any(d.prices for d in offer.departures), offer.external_id


def test_ponuda_pripada_svom_izvoru(scraped: tuple[BaseAdapter, list[OfferIn]]) -> None:
    adapter, offers = scraped
    assert {o.source_slug for o in offers} == {adapter.source_slug}
    ids = [o.external_id for o in offers]
    assert all(i.strip() for i in ids)
    assert len(ids) == len(set(ids)), "isti external_id dva puta u jednom prolazu"


def test_link_vodi_na_domen_agencije(scraped: tuple[BaseAdapter, list[OfferIn]]) -> None:
    adapter, offers = scraped
    for offer in offers:
        parts = urlsplit(offer.url)
        assert parts.scheme == "https", offer.url
        assert parts.hostname in adapter.allowed_domains, offer.url


def test_datumi_termina(scraped: tuple[BaseAdapter, list[OfferIn]]) -> None:
    _, offers = scraped
    for offer in offers:
        for d in offer.departures:
            where = f"{offer.external_id} {d.start_date}"
            assert d.start_date < d.end_date, where
            assert d.nights == (d.end_date - d.start_date).days, where
            # Fixture-i su snimljeni 2026; godina se zaključuje iz teksta bez godine.
            assert date(2026, 1, 1) <= d.start_date <= date(2028, 12, 31), where


def test_cene(scraped: tuple[BaseAdapter, list[OfferIn]]) -> None:
    _, offers = scraped
    for offer in offers:
        for d in offer.departures:
            for p in d.prices:
                where = f"{offer.external_id} {d.start_date} {p.room_code} {p.amount}"
                assert isinstance(p.amount, Decimal), where
                assert Decimal(0) < p.amount <= _MAX_AMOUNT, where
                assert p.amount == p.amount.quantize(Decimal("0.01")), where
                assert p.currency in _CURRENCIES, where
                # Puna cena se čuva i kad je sajt greškom napiše nižu od akcijske (fixture
                # Sole Azur ima takav zapis); akcija je samo kad je puna cena zaista viša.
                promo = p.original_amount is not None and p.original_amount > p.amount
                assert p.is_promo == promo, where


def test_jedna_cena_po_sobi_i_slotu(scraped: tuple[BaseAdapter, list[OfferIn]]) -> None:
    """Dve cene za istu sobu, slot i osnovu u istom terminu: solver ne bi znao koja važi."""
    _, offers = scraped
    for offer in offers:
        for d in offer.departures:
            keys = [
                (p.room_code, p.slot, p.pricing_basis, p.board_type, p.child_age_from)
                for p in d.prices
            ]
            assert len(keys) == len(set(keys)), f"{offer.external_id} {d.start_date}"


def test_isti_ulaz_daje_isti_otisak(scraped: tuple[BaseAdapter, list[OfferIn]]) -> None:
    adapter, offers = scraped
    _, again = _scrape(adapter.source_slug)
    assert [o.content_hash() for o in again] == [o.content_hash() for o in offers]
