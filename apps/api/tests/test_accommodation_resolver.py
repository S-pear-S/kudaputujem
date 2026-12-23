"""`AccommodationResolver` — ADR 0001 korak 4, poruka 16 (31.08.2026), i ADR 0003.

Prva verzija upita je tražila alias SAMO po `normalized`, bez filtera po destinaciji — "Vila
Marija" u Sitoniji i "Vila Marija" u Budvi bi postali isti `accommodation_id`, i cene dva
različita hotela bi se tiho spojile. Prvi test ispod PADA na toj staroj upitnoj formi —
provereno pre pisanja `resolver.py` (privremeni skript van repoa, kopija starog upita,
`id_budva == id_sitonija == 1`) — i prolazi na ispravci sa `destination_id` filterom.
Vidi `apps/api/migrations/sql/V4__accommodation_alias_destination.sql` i CLAUDE.md §13.
"""

from __future__ import annotations

import os
import uuid

import pytest
from travelcore.enums import AccommodationKind, ProductKind
from travelcore.models import AccommodationIn, OfferIn
from travelcore.normalize.text import slugify

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = [
    pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL"),
    pytest.mark.database_ingest,  # kod upisa, zove ga samo /internal (bezbednost-v2 B1)
]

_BUDVA_ID = 47
_SITONIJA_ID = 71


@pytest.fixture
def source_id() -> int:
    from travelapi.crawl.service import find_source

    return find_source("soleazur-grcka").id


def test_same_name_different_destinations_creates_two_accommodations(source_id: int) -> None:
    from travelapi import db
    from travelapi.accommodation.resolver import resolve_or_create

    name = f"Vila Marija Test {uuid.uuid4().hex[:8]}"
    with db.transaction() as conn:
        id_budva = resolve_or_create(conn, AccommodationIn(name=name), _BUDVA_ID, source_id)
        id_sitonija = resolve_or_create(conn, AccommodationIn(name=name), _SITONIJA_ID, source_id)

    assert id_budva is not None
    assert id_sitonija is not None
    assert id_budva != id_sitonija


def test_same_name_same_destination_reuses_accommodation(source_id: int) -> None:
    from travelapi import db
    from travelapi.accommodation.resolver import resolve_or_create

    name = f"Ridos House Test {uuid.uuid4().hex[:8]}"
    with db.transaction() as conn:
        first = resolve_or_create(conn, AccommodationIn(name=name), _SITONIJA_ID, source_id)
    with db.transaction() as conn:
        second = resolve_or_create(conn, AccommodationIn(name=name), _SITONIJA_ID, source_id)

    assert first is not None
    assert first == second


# --- N1 iz docs/design/normalizacija-v1.md: vrsta objekta i zvezdice


@pytest.fixture
def other_source_id() -> int:
    from travelapi.crawl.service import find_source

    return find_source("oktopod-grcka").id


def _resolve(accommodation: AccommodationIn, destination_id: int | None, source_id: int) -> int:
    from travelapi import db
    from travelapi.accommodation.resolver import resolve_or_create

    with db.transaction() as conn:
        found = resolve_or_create(conn, accommodation, destination_id, source_id)
    assert found is not None
    return found


def _unique() -> str:
    return f"Marija x{uuid.uuid4().hex[:8]}"


def test_villa_and_hotel_with_same_name_stay_apart(source_id: int, other_source_id: int) -> None:
    name = _unique()
    villa = AccommodationIn(name=f"Vila {name}", kind=AccommodationKind.VILLA, stars=2)
    hotel = AccommodationIn(name=f"Hotel {name}", kind=AccommodationKind.HOTEL, stars=5)

    villa_id = _resolve(villa, _SITONIJA_ID, source_id)
    hotel_id = _resolve(hotel, _SITONIJA_ID, other_source_id)

    assert villa_id != hotel_id
    # Drugi objekat je zapamćen, pa sledeća ponuda za njega ne pravi treći.
    assert _resolve(hotel, _SITONIJA_ID, source_id) == hotel_id
    assert _resolve(villa, _SITONIJA_ID, other_source_id) == villa_id


def test_both_objects_from_one_source_are_remembered(source_id: int) -> None:
    name = _unique()
    villa = AccommodationIn(name=f"Vila {name}", kind=AccommodationKind.VILLA)
    hotel = AccommodationIn(name=f"Hotel {name}", kind=AccommodationKind.HOTEL)

    villa_id = _resolve(villa, _SITONIJA_ID, source_id)
    hotel_id = _resolve(hotel, _SITONIJA_ID, source_id)

    assert villa_id != hotel_id
    assert _resolve(hotel, _SITONIJA_ID, source_id) == hotel_id


def test_different_kind_alone_is_enough(source_id: int, other_source_id: int) -> None:
    name = _unique()
    villa = AccommodationIn(name=f"Vila {name}", kind=AccommodationKind.VILLA)
    apartment = AccommodationIn(name=f"Apartmani {name}", kind=AccommodationKind.APARTMENT)

    assert _resolve(villa, _SITONIJA_ID, source_id) != _resolve(
        apartment, _SITONIJA_ID, other_source_id
    )


def test_stars_written_in_the_name_count(source_id: int, other_source_id: int) -> None:
    name = _unique()
    three = AccommodationIn(name=f"Hotel {name} 3*", kind=AccommodationKind.HOTEL)
    five = AccommodationIn(name=f"Hotel {name} 5*", kind=AccommodationKind.HOTEL)

    assert _resolve(three, _SITONIJA_ID, source_id) != _resolve(five, _SITONIJA_ID, other_source_id)


def test_missing_kind_and_stars_do_not_block(source_id: int, other_source_id: int) -> None:
    name = _unique()
    full = AccommodationIn(name=f"Hotel {name} 3*", kind=AccommodationKind.HOTEL)
    bare = AccommodationIn(name=name, kind=AccommodationKind.OTHER)

    assert _resolve(full, _SITONIJA_ID, source_id) == _resolve(bare, _SITONIJA_ID, other_source_id)


def test_bare_name_does_not_bridge_villa_and_hotel(source_id: int, other_source_id: int) -> None:
    """Zapis bez vrste se spoji sa vilom; hotel posle toga ne sme preko njega do vile."""
    name = _unique()
    bare = AccommodationIn(name=name, kind=AccommodationKind.OTHER)
    villa = AccommodationIn(name=f"Vila {name} 2*", kind=AccommodationKind.VILLA)
    hotel = AccommodationIn(name=f"Hotel {name} 5*", kind=AccommodationKind.HOTEL)

    bare_id = _resolve(bare, _SITONIJA_ID, source_id)

    assert _resolve(villa, _SITONIJA_ID, other_source_id) == bare_id
    assert _resolve(hotel, _SITONIJA_ID, other_source_id) != bare_id


def test_bare_name_with_two_candidates_is_not_guessed(source_id: int, other_source_id: int) -> None:
    name = _unique()
    villa = AccommodationIn(name=f"Vila {name}", kind=AccommodationKind.VILLA)
    hotel = AccommodationIn(name=f"Hotel {name}", kind=AccommodationKind.HOTEL)
    known = {_resolve(villa, _SITONIJA_ID, source_id), _resolve(hotel, _SITONIJA_ID, source_id)}

    bare_id = _resolve(
        AccommodationIn(name=name, kind=AccommodationKind.OTHER), _SITONIJA_ID, other_source_id
    )

    assert bare_id not in known
    assert _alias_statuses(bare_id) == ["PENDING"]


def _alias_statuses(accommodation_id: int) -> list[str]:
    from travelapi import db

    with db.transaction() as conn:
        rows = conn.execute(
            "SELECT status FROM accommodation_alias WHERE accommodation_id = %(id)s",
            {"id": accommodation_id},
        ).fetchall()
    return [row["status"] for row in rows]


# --- N2: nepoznato mesto nije isto mesto


def test_same_name_in_unknown_place_is_not_merged(source_id: int, other_source_id: int) -> None:
    villa = AccommodationIn(name=f"Vila Sunce {uuid.uuid4().hex[:8]}", kind=AccommodationKind.VILLA)

    first = _resolve(villa, None, source_id)
    second = _resolve(villa, None, other_source_id)

    assert first != second
    assert _alias_statuses(first) == ["PENDING"]
    assert _alias_statuses(second) == ["PENDING"]


def test_external_id_made_from_the_name_is_not_proof(source_id: int) -> None:
    """Oba današnja adaptera u `external_id` upisuju `slugify(ime)`, a ne broj sa sajta."""
    name = f"Vila Sunce {uuid.uuid4().hex[:8]}"
    villa = AccommodationIn(name=name, kind=AccommodationKind.VILLA, external_id=slugify(name))

    assert _resolve(villa, None, source_id) != _resolve(villa, None, source_id)
    assert _resolve(villa, _BUDVA_ID, source_id) != _resolve(villa, _SITONIJA_ID, source_id)


def test_real_external_id_still_wins_without_a_place(source_id: int) -> None:
    number = uuid.uuid4().hex
    villa = AccommodationIn(name=f"Vila Sunce {number[:8]}", external_id=number)

    assert _resolve(villa, None, source_id) == _resolve(villa, None, source_id)


def test_same_offer_keeps_its_accommodation_every_day(source_id: int) -> None:
    """Bez ovoga bi ponuda sa nepoznatim mestom svaki dan dobijala nov smeštaj."""
    from travelapi import db
    from travelapi.ingest.writer import write

    suffix = uuid.uuid4().hex[:8]
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT agency_id FROM source WHERE id = %(id)s", {"id": source_id}
        ).fetchone()
    assert row is not None

    def day(title: str) -> int:
        offer = OfferIn(
            source_slug="soleazur-grcka",
            external_id=f"nepoznato-mesto-{suffix}",
            product_kind=ProductKind.ACCOMMODATION,
            title=title,
            url="https://soleazur.rs/probna",
            destination_raw=f"Nepoznato mesto {suffix}",
            accommodation=AccommodationIn(
                name=f"Vila Sunce {suffix}", kind=AccommodationKind.VILLA
            ),
        )
        offer_id = write(offer, source_id, row["agency_id"]).offer_id
        with db.transaction() as conn:
            found = conn.execute(
                "SELECT accommodation_id, (SELECT count(*) FROM accommodation"
                " WHERE name = %(name)s) AS total FROM offer WHERE id = %(id)s",
                {"id": offer_id, "name": f"Vila Sunce {suffix}"},
            ).fetchone()
        assert found is not None
        assert found["total"] == 1
        accommodation_id: int = found["accommodation_id"]
        return accommodation_id

    first = day("Vila Sunce")
    assert day("Vila Sunce") == first
    assert day("Vila Sunce, nov naslov") == first


# --- ADR 0007, tačka 1: sličnost samo predlaže


def _proposals(accommodation_id: int) -> list[tuple[int, str, str]]:
    from travelapi import db

    with db.transaction() as conn:
        rows = conn.execute(
            "SELECT candidate_id, similarity, status FROM accommodation_proposal"
            " WHERE accommodation_id = %(id)s ORDER BY candidate_id",
            {"id": accommodation_id},
        ).fetchall()
    return [(row["candidate_id"], str(row["similarity"]), row["status"]) for row in rows]


def test_similar_name_only_proposes(source_id: int, other_source_id: int) -> None:
    unique = f"x{uuid.uuid4().hex}"
    first = AccommodationIn(name=f"{unique} Panorama Beach", kind=AccommodationKind.OTHER)
    second = AccommodationIn(name=f"{unique} Panorama Beachs", kind=AccommodationKind.OTHER)

    first_id = _resolve(first, _SITONIJA_ID, source_id)
    second_id = _resolve(second, _SITONIJA_ID, other_source_id)

    assert first_id != second_id
    assert _alias_statuses(second_id) == ["PENDING"]
    ((candidate_id, similarity, status),) = _proposals(second_id)
    assert (candidate_id, status) == (first_id, "PENDING")
    assert 0.9 <= float(similarity) < 1


def test_similarity_ignores_the_word_hotel(source_id: int, other_source_id: int) -> None:
    """Ranije se skraćeno ime poredilo sa punim, pa "Hotel" obori sličnost ispod praga."""
    unique = f"x{uuid.uuid4().hex}"
    first = AccommodationIn(name=f"Hotel Apartments Resort {unique} Panorama Beach")
    second = AccommodationIn(name=f"{unique} Panorama Beachs")
    first_id = _resolve(first, _SITONIJA_ID, source_id)
    second_id = _resolve(second, _SITONIJA_ID, other_source_id)
    assert [p[0] for p in _proposals(second_id)] == [first_id]


def test_different_number_is_not_even_proposed(source_id: int, other_source_id: int) -> None:
    unique = f"x{uuid.uuid4().hex}"
    first = _resolve(AccommodationIn(name=f"Sun Beach {unique}"), _SITONIJA_ID, source_id)
    second = _resolve(AccommodationIn(name=f"Sun Beach {unique} 2"), _SITONIJA_ID, other_source_id)
    assert first != second
    assert _proposals(second) == []
    assert _alias_statuses(second) == ["CONFIRMED"]


def test_safe_rules_still_merge(source_id: int, other_source_id: int) -> None:
    name = f"Porto x{uuid.uuid4().hex[:8]}"
    first = _resolve(AccommodationIn(name=f"Hotel {name} 3*"), _SITONIJA_ID, source_id)
    second = _resolve(AccommodationIn(name=f"{name} HOTEL"), _SITONIJA_ID, other_source_id)
    assert first == second


def test_same_name_of_another_kind_is_proposed(source_id: int, other_source_id: int) -> None:
    name = _unique()
    villa = AccommodationIn(name=f"Vila {name}", kind=AccommodationKind.VILLA)
    hotel = AccommodationIn(name=f"Hotel {name}", kind=AccommodationKind.HOTEL)
    villa_id = _resolve(villa, _SITONIJA_ID, source_id)
    hotel_id = _resolve(hotel, _SITONIJA_ID, other_source_id)
    assert _proposals(hotel_id) == [(villa_id, "1.000", "PENDING")]


def test_every_possible_candidate_is_proposed(source_id: int, other_source_id: int) -> None:
    name = _unique()
    villa = AccommodationIn(name=f"Vila {name}", kind=AccommodationKind.VILLA)
    hotel = AccommodationIn(name=f"Hotel {name}", kind=AccommodationKind.HOTEL)
    known = [_resolve(a, _SITONIJA_ID, source_id) for a in (villa, hotel)]
    bare = AccommodationIn(name=name, kind=AccommodationKind.OTHER)
    bare_id = _resolve(bare, _SITONIJA_ID, other_source_id)
    assert [p[0] for p in _proposals(bare_id)] == known


# --- ADR 0007, tačka 1: ime od jedne reči nije dovoljno određeno


def _word() -> str:
    """Jedna reč od samih slova, kao "Marija"."""
    return "marija" + "".join(chr(ord("a") + int(c, 16)) for c in uuid.uuid4().hex[:10])


@pytest.mark.parametrize("pattern", ["{}", "Vila {}", "Hotel {} 3*", "Vila {} 2"])
def test_one_word_name_is_only_proposed(
    source_id: int, other_source_id: int, pattern: str
) -> None:
    accommodation = AccommodationIn(name=pattern.format(_word()), kind=AccommodationKind.OTHER)
    first_id = _resolve(accommodation, _SITONIJA_ID, source_id)
    second_id = _resolve(accommodation, _SITONIJA_ID, other_source_id)

    assert first_id != second_id
    assert _alias_statuses(second_id) == ["PENDING"]
    assert _proposals(second_id) == [(first_id, "1.000", "PENDING")]


def test_one_source_means_the_same_object_by_the_same_name(
    source_id: int, other_source_id: int
) -> None:
    """Isti objekat stiže kao više ponuda istog izvora (bus i sopstveni prevoz)."""
    villa = AccommodationIn(name=f"Vila {_word()}", kind=AccommodationKind.VILLA)
    first_id = _resolve(villa, _SITONIJA_ID, source_id)
    assert _resolve(villa, _SITONIJA_ID, source_id) == first_id

    # I kad smeštaj čeka odluku, druga ponuda istog izvora ne pravi još jedan.
    waiting_id = _resolve(villa, _SITONIJA_ID, other_source_id)
    assert waiting_id != first_id
    assert _resolve(villa, _SITONIJA_ID, other_source_id) == waiting_id


def test_one_source_with_other_stars_is_another_object(source_id: int) -> None:
    name = f"Vila {_word()}"
    two = AccommodationIn(name=name, kind=AccommodationKind.VILLA, stars=2)
    five = AccommodationIn(name=name, kind=AccommodationKind.VILLA, stars=5)
    assert _resolve(two, _SITONIJA_ID, source_id) != _resolve(five, _SITONIJA_ID, source_id)
