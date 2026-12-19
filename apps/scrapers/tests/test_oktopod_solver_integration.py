"""Integracioni test: oktopod parser -> OccupancySolver, cela putanja HTML -> cena.

Instrukcija 12 (poruka 12), odeljak "Oktopod: ovo nije bug, nego nešto gore".
Parser i solver su dosad testirani odvojeno (`test_oktopod.py`, `test_occupancy.py`);
greška ovog tipa živi IZMEĐU njih i nijedan odvojeni test je ne bi video.

Oktopod objavljuje „Broj plativih osoba" odvojeno od ležajeva. Za „1/3+1 STD" to je 4: tri
osnovna i jedan pomoćni ležaj, a naplaćuju se četiri osobe. Adapter upisuje ležajeve u
`capacity_adults` i `capacity_extra`, a plative osobe u `min_paying`
(`docs/design/kapacitet-v1.md`).
"""

from __future__ import annotations

import pathlib
from datetime import date
from decimal import Decimal

from travelapi.pricing.occupancy import OccupancySolver, Party, PriceOption
from travelcore.models import DepartureIn

from travelscrape.adapters.oktopod import parse_hotel_page

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "oktopod" / "putovanje_vila_penny.html"
URL = "https://www.oktopod.rs/sr/putovanje/vila-penny-hanioti/8339"
REFERENCE = date(2026, 1, 1)


def _options(departure: DepartureIn) -> list[PriceOption]:
    return [
        PriceOption(
            room_code=p.room_code,
            room_name=p.room_name,
            capacity_adults=p.capacity_adults,
            capacity_extra=p.capacity_extra,
            capacity_total=p.capacity_total,
            min_paying=p.min_paying,
            slot=p.slot,
            pricing_basis=p.pricing_basis,
            amount=p.amount,
            currency=p.currency,
            child_age_from=p.child_age_from,
            child_age_to=p.child_age_to,
        )
        for p in departure.prices
    ]


def test_1_3_plus_1_std_cena_za_cetvoro_je_cetiri_puta_cena_iz_tabele() -> None:
    """10-noćni termin 09.06-19.06.2026: '1/3+1 STD' u fixture-u piše 200,
    'Broj plativih osoba' piše 4. Solver mora dati 4 x 200 = 800, ne manje
    (npr. da pogrešno smesti nekog na jeftiniji pomoćni ležaj) ni više.

    Alternative koje solver razmatra i odbacuje kao skuplje: dve sobe '1/2 STD'
    (2 x 265 x 2 = 1060), '1/2 STD' + '1/2 STD RENOV*' (530 + 570 = 1100) — sve
    skuplje od jedne '1/3+1 STD' sobe. Nijedna kombinacija sa jednim gostom u
    sobi nije moguća jer oktopod ne objavljuje SINGLE_SUPPLEMENT.
    """
    offers = parse_hotel_page(FIXTURE.read_text(encoding="utf-8"), URL, reference=REFERENCE)
    offer = offers[0]
    departure = next(
        d for d in offer.departures if d.nights == 10 and d.start_date == date(2026, 6, 9)
    )
    price = next(p for p in departure.prices if p.room_code == "1/3+1-std")
    assert price.amount == Decimal("200")
    assert (price.capacity_adults, price.capacity_extra, price.min_paying) == (3, 1, 4)

    options = _options(departure)
    result = OccupancySolver().solve(options, Party(adults=4), nights=departure.nights)

    assert result is not None
    assert str(result.total) == "800.00"
    assert result.room_count == 1
    assert result.rooms[0].room_code == "1/3+1-std"


# Snimljeno pre uvođenja `min_paying`. Cena za 2 do 8 odraslih; za jednog je nema, jer
# Oktopod ne objavljuje doplatu za jednokrevetnu.
_PRICES_FOR_2_TO_8 = {
    (date(2026, 5, 20), 10): "340.00 435.00 520.00 775.00 860.00 955.00 1040.00",
    (date(2026, 5, 25), 7): "320.00 405.00 480.00 725.00 800.00 885.00 960.00",
    (date(2026, 5, 30), 10): "400.00 510.00 600.00 910.00 1000.00 1110.00 1200.00",
    (date(2026, 6, 1), 7): "340.00 435.00 520.00 775.00 860.00 955.00 1040.00",
    (date(2026, 6, 8), 7): "390.00 495.00 580.00 885.00 970.00 1075.00 1160.00",
    (date(2026, 6, 9), 10): "530.00 675.00 800.00 1205.00 1330.00 1475.00 1600.00",
    (date(2026, 8, 3), 7): "840.00 990.00 1160.00 1830.00 1980.00 2150.00 2320.00",
    (date(2026, 8, 28), 10): "660.00 840.00 1000.00 1500.00 1660.00 1840.00 2000.00",
    (date(2026, 9, 17), 10): "420.00 540.00 640.00 960.00 1060.00 1180.00 1280.00",
    (date(2026, 9, 21), 7): "360.00 450.00 560.00 810.00 900.00 1010.00 1120.00",
}


def test_cene_za_1_do_8_odraslih_su_iste_kao_pre_min_paying() -> None:
    (offer,) = parse_hotel_page(FIXTURE.read_text(encoding="utf-8"), URL, reference=REFERENCE)
    actual = {}
    for departure in offer.departures:
        assert departure.nights is not None
        totals = [
            OccupancySolver().minimum_for_adults(_options(departure), adults, departure.nights)
            for adults in range(1, 9)
        ]
        assert totals[0] is None
        actual[(departure.start_date, departure.nights)] = " ".join(
            str(t.total) if t else "-" for t in totals[1:]
        )
    assert actual == _PRICES_FOR_2_TO_8
