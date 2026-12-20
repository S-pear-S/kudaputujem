"""Potvrda mesta i smeštaja: odluka odmah važi i za već upisane ponude."""

from __future__ import annotations

import contextlib
import io
import os
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from travelcore.enums import AccommodationKind, ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = [
    pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL"),
    pytest.mark.database_owner,  # komandu pokreće vlasnik, ne API
]

_SOLEAZUR = "soleazur-grcka"
_OKTOPOD = "oktopod-grcka"


@pytest.fixture
def client() -> TestClient:
    from travelapi.app import app
    from travelapi.config import settings

    return TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})


@pytest.fixture
def word() -> str:
    """Jedna reč od samih slova, drugačija u svakom testu."""
    return "proba" + "".join(chr(ord("a") + int(c, 16)) for c in uuid.uuid4().hex[:12])


def _ingest(
    client: TestClient,
    name: str,
    *,
    slug: str = _SOLEAZUR,
    place: str = "Hanioti",
    number: int = 1,
    price: str = "100",
) -> str:
    """Upisuje jednu ponudu i vraća ishod."""
    kind = AccommodationKind.VILLA if name.startswith("Vila") else AccommodationKind.HOTEL
    offer = OfferIn(
        source_slug=slug,
        external_id=f"potvrda-{name}-{number}",
        product_kind=ProductKind.PACKAGE,
        title=f"{name} {number}",
        url=f"https://{slug.split('-')[0]}.rs/potvrda/{number}",
        destination_raw=place,
        accommodation=AccommodationIn(name=name, kind=kind),
        departures=[
            DepartureIn(
                start_date=date(2097, 7, 1),
                end_date=date(2097, 7, 11),
                transport_type=TransportType.OWN,
                prices=[PriceIn(room_code="1/2", amount=Decimal(price))],
            )
        ],
    )
    run_id = client.post("/internal/runs", json={"source_slug": slug}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=slug, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json")).json()
    (outcome,) = [k for k in ("created", "updated", "unchanged", "failed") if result[k]]
    return outcome


def _query(sql: str, **params: Any) -> list[dict[str, Any]]:
    from travelapi import db

    with db.transaction() as conn:
        return conn.execute(sql, params).fetchall()


def _accommodation_ids(word: str) -> list[int]:
    """Smeštaj svake ponude čiji naslov nosi tu reč, po redu upisa."""
    rows = _query(
        "SELECT accommodation_id FROM offer WHERE title ILIKE %(t)s ORDER BY id", t=f"%{word}%"
    )
    return [row["accommodation_id"] for row in rows]


def _titles(client: TestClient, slug: str) -> list[str]:
    params = {"destinationSlug": slug, "dateFrom": "2097-01-01", "dateTo": "2097-12-31"}
    response = client.get("/api/search", params=params)
    assert response.status_code == 200, response.text
    return sorted(card["title"] for card in response.json()["data"])


def _run(*answers: str, about: str) -> None:
    """Pušta komandu. Na pitanja koja se ne tiču ovog testa odgovara sa "preskoči"."""
    from travelapi import review

    waiting = list(answers)
    out = io.StringIO()

    def ask(_: str) -> str:
        shown = out.getvalue().rsplit("\n\n", 1)[-1]
        return waiting.pop(0) if waiting and about in shown else ""

    with contextlib.redirect_stdout(out):
        review.main([], ask=ask)
    assert waiting == [], out.getvalue()


# ------------------------------------------------------------------------- mesta


def test_confirmed_place_makes_old_offers_searchable(client: TestClient, word: str) -> None:
    _ingest(client, f"Hotel {word}", place=f"Mesto {word}")
    assert _titles(client, "hanioti") == []

    _run("hanioti", about=word)

    assert _titles(client, "hanioti") == [f"Hotel {word} 1"]
    (row,) = _query(
        "SELECT country_code FROM offer WHERE title = %(t)s", t=f"Hotel {word} 1"
    )
    assert row["country_code"] == "GR"
    # Sledeći krug: ponuda se nije promenila, i smeštaj i mesto ostaju.
    before = _accommodation_ids(word)
    assert _ingest(client, f"Hotel {word}", place=f"Mesto {word}") == "unchanged"
    assert _ingest(client, f"Hotel {word}", place=f"Mesto {word}", price="90") == "updated"
    assert _accommodation_ids(word) == before
    assert _titles(client, "hanioti") == [f"Hotel {word} 1"]


def test_offer_older_than_the_column_is_fixed_by_next_round(
    client: TestClient, word: str
) -> None:
    """Ponuda upisana pre V16 nema `destination_raw`, pa je potvrda ne vidi."""
    from travelapi import db

    _ingest(client, f"Hotel {word}", place=f"Mesto {word}")
    with db.transaction() as conn:
        conn.execute(
            "UPDATE offer SET destination_raw = NULL WHERE title = %(t)s", {"t": f"Hotel {word} 1"}
        )
    _run("hanioti", about=word)
    assert _titles(client, "hanioti") == []

    assert _ingest(client, f"Hotel {word}", place=f"Mesto {word}") == "updated"
    assert _titles(client, "hanioti") == [f"Hotel {word} 1"]
    assert _ingest(client, f"Hotel {word}", place=f"Mesto {word}") == "unchanged"


def test_place_is_confirmed_by_number(client: TestClient) -> None:
    _ingest(client, "Hotel Broj", place="Haniotis Beach Kasandra")
    _run("1", about="Haniotis Beach Kasandra")
    (row,) = _query(
        "SELECT d.slug FROM destination_alias a JOIN destination d ON d.id = a.destination_id"
        " WHERE a.raw_name = 'Haniotis Beach Kasandra' AND a.status = 'CONFIRMED'"
    )
    assert row["slug"]


def test_wrong_answer_is_asked_again(client: TestClient, word: str) -> None:
    _ingest(client, f"Hotel {word}", place=f"Mesto {word}")
    _run("99", "nema-tog-sluga", "hanioti", about=word)
    assert _titles(client, "hanioti") == [f"Hotel {word} 1"]


def test_place_decision_is_limited_to_its_source(client: TestClient, word: str) -> None:
    _ingest(client, f"Hotel {word}", place=f"Mesto {word}")
    _ingest(client, f"Hotel {word}", place=f"Mesto {word}", slug=_OKTOPOD, number=2)
    _run("hanioti", about=word)
    assert len(_titles(client, "hanioti")) == 1


def test_rejected_place_is_not_offered_again(client: TestClient, word: str) -> None:
    _ingest(client, f"Hotel {word}", place=f"Mesto {word}")
    _run("o", about=word)
    _ingest(client, f"Hotel {word}", place=f"Mesto {word}", price="90")
    (row,) = _query(
        "SELECT status FROM destination_alias WHERE raw_name = %(n)s", n=f"Mesto {word}"
    )
    assert row["status"] == "REJECTED"
    assert _titles(client, "hanioti") == []


def test_confirmed_place_joins_offers_of_one_object(client: TestClient, word: str) -> None:
    """Dve ponude istog izvora su bez mesta bile dva smeštaja."""
    for number in (1, 2):
        _ingest(client, f"Vila {word}", place=f"Mesto {word}", number=number)
    first, second = _accommodation_ids(word)
    assert first != second

    _run("hanioti", about=word)
    first, second = _accommodation_ids(word)
    assert first == second


def test_confirmed_place_still_only_proposes_one_word(client: TestClient, word: str) -> None:
    _ingest(client, f"Vila {word}")
    _ingest(client, f"Vila {word}", slug=_OKTOPOD, place=f"Mesto {word}", number=2)
    _run("hanioti", about=word)
    first, second = _accommodation_ids(word)
    assert first != second
    assert len(_pending(second)) == 1


# ------------------------------------------------------------------------- smeštaji


def _pending(accommodation_id: int) -> list[int]:
    return [
        row["candidate_id"]
        for row in _query(
            "SELECT candidate_id FROM accommodation_proposal"
            " WHERE accommodation_id = %(id)s AND status = 'PENDING'",
            id=accommodation_id,
        )
    ]


def test_confirmed_pair_moves_old_offers(client: TestClient, word: str) -> None:
    _ingest(client, f"Vila {word}")
    _ingest(client, f"Vila {word}", slug=_OKTOPOD, number=2)
    first, second = _accommodation_ids(word)
    assert _pending(second) == [first]

    _run("d", about=word)

    assert _accommodation_ids(word) == [first, first]
    # Izmenjena i nova ponuda istog izvora ostaju uz potvrđen smeštaj.
    _ingest(client, f"Vila {word}", slug=_OKTOPOD, number=2, price="90")
    _ingest(client, f"Vila {word}", slug=_OKTOPOD, number=3)
    assert _accommodation_ids(word) == [first] * 3


def test_owner_may_join_different_kinds(client: TestClient, word: str) -> None:
    """Odluka važi i posle izmene ponude, iako se vrsta protivi."""
    _ingest(client, f"Vila {word}")
    _ingest(client, f"Hotel {word}", number=2)
    first, second = _accommodation_ids(word)
    assert first != second
    _run("d", about=word)
    _ingest(client, f"Hotel {word}", number=2, price="90")
    assert _accommodation_ids(word) == [first, first]


def test_rejected_pair_stays_apart_and_is_remembered(client: TestClient, word: str) -> None:
    _ingest(client, f"Vila {word}")
    _ingest(client, f"Vila {word}", slug=_OKTOPOD, number=2)
    before = _accommodation_ids(word)

    _run("o", about=word)
    _ingest(client, f"Vila {word}", slug=_OKTOPOD, number=2, price="90")
    _ingest(client, f"Vila {word}", slug=_OKTOPOD, number=3)

    assert _accommodation_ids(word) == [*before, before[1]]
    assert _pending(before[1]) == []


def test_skip_and_quit_change_nothing(client: TestClient, word: str) -> None:
    _ingest(client, f"Vila {word}")
    _ingest(client, f"Vila {word}", slug=_OKTOPOD, number=2)
    first, second = _accommodation_ids(word)
    _run("", about=word)
    _run("k", about=word)
    assert _accommodation_ids(word) == [first, second]
    assert _pending(second) == [first]


def test_other_proposals_follow_the_joined_object(client: TestClient, word: str) -> None:
    from travelapi import db
    from travelapi.accommodation.review import confirm_same

    for number, name in enumerate((f"Vila {word}", f"Hotel {word}", f"Apartmani {word}"), 1):
        _ingest(client, name, slug=_OKTOPOD if number == 3 else _SOLEAZUR, number=number)
    villa, hotel, third = _accommodation_ids(word)
    with db.transaction() as conn:
        (row,) = conn.execute(
            "SELECT id FROM accommodation_proposal WHERE accommodation_id = %(a)s"
            " AND candidate_id = %(c)s",
            {"a": hotel, "c": villa},
        ).fetchall()
        confirm_same(conn, row["id"])
    assert hotel not in _pending(third)
    assert villa in _pending(third)


def test_list_changes_nothing_and_hides_control_characters(
    client: TestClient, word: str, capsys: pytest.CaptureFixture[str]
) -> None:
    from travelapi import review

    _ingest(client, f"Vila {word}")
    _ingest(client, f"Hotel {word}\x1b", slug=_OKTOPOD, number=2)
    _ingest(client, f"Hotel Mesto {word}", place=f"Mesto {word}", number=3)
    before = _accommodation_ids(word)

    review.main(["--list"], ask=lambda _: pytest.fail("spisak ne sme da pita"))

    out = capsys.readouterr().out
    assert f'MESTO "Mesto {word}"' in out
    assert f"Vila {word}" in out
    assert "vrsta objekta se razlikuje" in out
    assert "\x1b" not in out
    assert _accommodation_ids(word) == before
