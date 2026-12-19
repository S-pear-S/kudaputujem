"""`departure_price_index`: puni se pri upisu ponude, cenom iz solvera.

Plan iz docs/design/search-v1.md, odeljak 5, tačke 1, 3 i 8. Očekivana cena se računa
solverom direktno nad izlazom parsera, pa test ne veruje ničemu što je prošlo kroz bazu.
"""

from __future__ import annotations

import logging
import os
import uuid
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
import pytest
from travelcore.enums import PriceSlot, PricingBasis, ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, OfferIn, PriceIn
from travelscrape.adapters.oktopod import parse_hotel_page
from travelscrape.adapters.soleazur import parse_price_page

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_FIXTURES = Path(__file__).resolve().parents[3] / "apps" / "scrapers" / "tests" / "fixtures"
_START = date(2027, 5, 20)

Write = Callable[[OfferIn], int]


@pytest.fixture
def write() -> Iterator[Write]:
    """Upisuje ponudu pod jedinstvenim `external_id` i briše je posle testa."""
    from travelapi import db
    from travelapi.ingest import writer

    assert DATABASE_URL is not None
    if psycopg.conninfo.conninfo_to_dict(DATABASE_URL).get("dbname") != "kudaputujem_test":
        pytest.skip("upisuje ponude, radi samo u bazi kudaputujem_test")

    suffix = uuid.uuid4().hex[:8]
    written: set[int] = set()

    def _write(offer: OfferIn) -> int:
        with db.transaction() as conn:
            source = conn.execute(
                "SELECT id, agency_id FROM source WHERE slug = %(slug)s",
                {"slug": offer.source_slug},
            ).fetchone()
        assert source is not None
        unique = offer.model_copy(update={"external_id": f"{offer.external_id}-{suffix}"})
        offer_id = writer.write(unique, source["id"], source["agency_id"]).offer_id
        written.add(offer_id)
        return offer_id

    yield _write

    with db.transaction() as conn:
        conn.execute("DELETE FROM offer WHERE id = ANY(%(ids)s)", {"ids": list(written)})


def _offer(*prices: PriceIn, nights: int = 7) -> OfferIn:
    return OfferIn(
        source_slug="soleazur-grcka",
        external_id="indeks-cena",
        product_kind=ProductKind.PACKAGE,
        title="Probni apartman",
        url="https://soleazur.rs/proba",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name="Probni apartman", destination_raw="Hanioti"),
        transport_type=TransportType.OWN,
        departures=[
            DepartureIn(
                start_date=_START,
                end_date=_START + timedelta(days=nights),
                transport_type=TransportType.OWN,
                prices=list(prices),
            )
        ],
    )


def _adult(amount: str, currency: str = "EUR") -> PriceIn:
    return PriceIn(room_code="1/2", amount=Decimal(amount), currency=currency)


def _index(offer_id: int) -> list[dict[str, Any]]:
    from travelapi import db

    with db.transaction() as conn:
        return conn.execute(
            """
            SELECT i.*, d.start_date, d.end_date
            FROM departure_price_index i JOIN departure d ON d.id = i.departure_id
            WHERE i.offer_id = %(id)s ORDER BY d.start_date, d.end_date, i.pax
            """,
            {"id": offer_id},
        ).fetchall()


def _totals(offer_id: int) -> dict[int, str]:
    return {row["pax"]: str(row["total_amount"]) for row in _index(offer_id)}


def _expected(offer: OfferIn) -> dict[tuple[date, date, int], str]:
    from travelapi.pricing.occupancy import MAX_ADULTS, OccupancySolver, PriceOption

    out = {}
    for departure in offer.departures:
        assert departure.nights is not None
        options = [
            PriceOption(
                room_code=p.room_code,
                capacity_adults=p.capacity_adults,
                capacity_extra=p.capacity_extra,
                capacity_total=p.capacity_total,
                min_paying=p.min_paying,
                slot=p.slot,
                pricing_basis=p.pricing_basis,
                amount=p.amount,
                currency=p.currency or offer.currency,
            )
            for p in departure.prices
        ]
        for adults in range(1, MAX_ADULTS + 1):
            solution = OccupancySolver().minimum_for_adults(options, adults, departure.nights)
            if solution is not None:
                key = (departure.start_date, departure.end_date, adults)
                out[key] = str(solution.total)
    return out


def _fixture_offers() -> list[OfferIn]:
    soleazur = (_FIXTURES / "soleazur" / "display_prices.html").read_text(encoding="utf-8")
    oktopod = (_FIXTURES / "oktopod" / "putovanje_vila_penny.html").read_text(encoding="utf-8")
    return [
        *parse_price_page(soleazur),
        *parse_hotel_page(
            oktopod,
            "https://www.oktopod.rs/sr/putovanje/vila-penny-hanioti/8339",
            reference=date(2026, 8, 16),
        ),
    ]


def test_cena_u_indeksu_jednaka_je_solveru(write: Write) -> None:
    offers = _fixture_offers()
    assert {o.source_slug for o in offers} == {"soleazur-grcka", "oktopod-grcka"}

    for offer in offers:
        expected = _expected(offer)
        assert expected  # inače test ništa ne dokazuje
        actual = {
            (row["start_date"], row["end_date"], row["pax"]): str(row["total_amount"])
            for row in _index(write(offer))
        }
        assert actual == expected


def test_cena_po_jedinici_i_noci(write: Write) -> None:
    """C2: 60 EUR po noći za 7 noći je 420, ne 60."""
    offer_id = write(
        _offer(
            PriceIn(
                room_code="A2/4",
                capacity_adults=4,
                capacity_total=4,
                slot=PriceSlot.UNIT,
                pricing_basis=PricingBasis.PER_UNIT_PER_NIGHT,
                amount=Decimal("60"),
                currency="EUR",
            )
        )
    )
    assert _totals(offer_id)[4] == "420.00"


def test_apartman_sa_samo_ukupnim_kapacitetom_je_jedna_jedinica(write: Write) -> None:
    offer_id = write(
        _offer(
            PriceIn(
                room_code="Apartman",
                capacity_total=4,
                slot=PriceSlot.UNIT,
                pricing_basis=PricingBasis.PER_UNIT_PER_NIGHT,
                amount=Decimal("60"),
            ),
            nights=1,
        )
    )
    row = next(row for row in _index(offer_id) if row["pax"] == 4)
    assert (str(row["total_amount"]), row["rooms_used"]) == ("60.00", 1)


def test_najmanji_broj_plativih_prolazi_kroz_bazu(write: Write) -> None:
    room = PriceIn(
        room_code="1/3+1",
        capacity_adults=3,
        capacity_extra=1,
        min_paying=4,
        amount=Decimal("100"),
    )
    assert _totals(write(_offer(room)))[3] == "400.00"


def test_ponovljen_ingest_ne_ostavlja_stare_redove(write: Write) -> None:
    offer_id = write(
        _offer(
            _adult("200"),
            PriceIn(room_code="1/3", capacity_adults=3, amount=Decimal("150"), currency="EUR"),
        )
    )
    assert _totals(offer_id)[3] == "450.00"

    assert write(_offer(_adult("210"))) == offer_id

    # Trokrevetna više ne postoji, pa neparan broj odraslih nema cenu.
    assert _totals(offer_id) == {2: "420.00", 4: "840.00", 6: "1260.00", 8: "1680.00"}


def test_naknadno_punjenje_vraca_iste_redove(write: Write) -> None:
    from travelapi import db
    from travelapi.pricing.price_index import rebuild_all

    offer_id = write(_offer(_adult("200")))
    before = _totals(offer_id)
    with db.transaction() as conn:
        conn.execute("DELETE FROM departure_price_index WHERE offer_id = %s", (offer_id,))
    assert _totals(offer_id) == {}

    rebuild_all()
    rebuild_all()  # ponovljeno pokretanje ne duplira redove
    assert _totals(offer_id) == before


def test_raspored_i_iznosi_u_dinarima(write: Write, monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi.pricing import price_index

    monkeypatch.setattr(price_index, "rate_to_rsd", lambda conn, currency: Decimal("117.20"))
    (two, four, *_) = _index(write(_offer(_adult("200"))))
    assert (two["pax"], two["rooms_used"], str(two["total_rsd"])) == (2, 1, "46880.00")
    assert (four["pax"], four["rooms_used"], str(four["per_person_rsd"])) == (4, 2, "23440.00")
    assert four["plan"] == [{"room_code": "1/2", "room_name": None, "count": 2}]


def test_kurs_iz_baze_ima_prednost_nad_rezervnim(caplog: pytest.LogCaptureFixture) -> None:
    from travelapi import db
    from travelapi.pricing.exchange import rate_to_rsd

    with db.transaction() as conn:
        assert rate_to_rsd(conn, "RSD") == Decimal("1")
        conn.execute("DELETE FROM exchange_rate WHERE currency = 'CHF'")
        assert rate_to_rsd(conn, "CHF") == Decimal("124.00")
        assert "CHF" in caplog.text
        caplog.clear()
        conn.execute(
            "INSERT INTO exchange_rate (rate_date, currency, rate_rsd) VALUES "
            "('2026-01-01', 'CHF', 120), ('2026-02-01', 'CHF', 121.5), ('2026-03-01', 'CHF', 0)"
        )
        # Kurs 0 bi sve cene sveo na nulu (C5), pa se preskače.
        assert rate_to_rsd(conn, "CHF") == Decimal("121.5")
        assert caplog.text == ""
        conn.rollback()


def test_nepoznata_valuta_nema_red_u_indeksu(
    write: Write, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        assert _index(write(_offer(_adult("200", currency="XYZ")))) == []
    assert "XYZ" in caplog.text
