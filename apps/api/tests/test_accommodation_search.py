"""Pretraga po imenu smeštaja: predlozi u `GET /api/destinations` i `accommodationId` u pretrazi.

Ponude su izmišljene: sačuvane stranice nemaju smeštaj koji nude dve agencije.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from travelcore.enums import AccommodationKind, BoardType, ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_FIRST = "soleazur-grcka"
_SECOND = "oktopod-grcka"
_JULY = date(2097, 7, 1)
_LAGUNA = AccommodationIn(name="Hotel Plava Laguna 4*", kind=AccommodationKind.HOTEL, stars=4)
_today = {"value": date(2097, 1, 1)}


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.search.router import today_in_belgrade

    _today["value"] = date(2097, 1, 1)
    app.dependency_overrides[today_in_belgrade] = lambda: _today["value"]
    yield TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})
    app.dependency_overrides.clear()


def _execute(query: str, **args: Any) -> list[dict[str, Any]]:
    """Priprema testa radi pod vlasnikom baze: API nema sva ova prava."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query, args)
        return cursor.fetchall() if cursor.description else []


def _ingest(
    client: TestClient,
    title: str,
    accommodation: AccommodationIn = _LAGUNA,
    *,
    slug: str = _FIRST,
    starts: tuple[date, ...] = (_JULY,),
    **fields: Any,
) -> int:
    """Upisuje ponudu i vraća `id` njenog smeštaja."""
    values: dict[str, Any] = {
        "product_kind": ProductKind.PACKAGE,
        "destination_raw": "Hanioti",
        "accommodation": accommodation,
    }
    offer = OfferIn(
        source_slug=slug,
        external_id=f"smestaj-{title}",
        title=title,
        url=f"https://{slug.split('-')[0]}.rs/ponuda",
        board_type=BoardType.BB,
        transport_type=TransportType.BUS,
        departures=[
            DepartureIn(
                start_date=start,
                end_date=start + timedelta(days=10),
                transport_type=TransportType.BUS,
                prices=[PriceIn(room_code="1/2", amount=Decimal(100), currency="EUR")],
            )
            for start in starts
        ],
        **{**values, **fields},
    )
    run_id = client.post("/internal/runs", json={"source_slug": slug}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=slug, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text
    row = _execute("SELECT accommodation_id FROM offer WHERE title = %(t)s", t=title)[0]
    accommodation_id: int = row["accommodation_id"]
    return accommodation_id


def _suggest(client: TestClient, q: str) -> list[dict[str, Any]]:
    response = client.get("/api/destinations", params={"q": q})
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()["accommodations"]
    return found


def _names(client: TestClient, q: str) -> list[str]:
    return [a["name"] for a in _suggest(client, q)]


def _search(client: TestClient, **params: object) -> dict[str, Any]:
    response = client.get("/api/search", params={k: str(v) for k, v in params.items()})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


# ------------------------------------------------------------------------------- predlozi


def test_oblik_predloga(client: TestClient) -> None:
    id_ = _ingest(client, "Prva", starts=(_JULY, _JULY + timedelta(days=10)))
    assert _ingest(client, "Druga", slug=_SECOND) == id_

    response = client.get("/api/destinations", params={"q": "plava lag"}).json()
    assert response == {
        "data": [],
        "accommodations": [
            {
                "id": id_,
                "name": "Hotel Plava Laguna 4*",
                "kind": "HOTEL",
                "stars": 4.0,
                "place": "Hanioti",
                "country": "Grčka",
                "activeOffers": 2,
                "similar": False,
            }
        ],
    }


@pytest.mark.parametrize(
    ("q", "similar"),
    [
        ("plava laguna", False),
        ("Hotel Plava Laguna", False),
        ("vila plava", False),  # vrsta objekta nije deo imena
        ("laguna", False),
        ("Плава Лагуна", False),
        ("хотел плава", False),
        ("plva laguna", True),
        ("Plava Lagnua", True),
        ("Плава Лагна", True),
        ("hotel plava lguna 4*", True),
    ],
)
def test_pismo_greska_i_vrsta_objekta(client: TestClient, q: str, similar: bool) -> None:
    _ingest(client, "Prva")
    assert [(a["name"], a["similar"]) for a in _suggest(client, q)] == [
        ("Hotel Plava Laguna 4*", similar)
    ]


@pytest.mark.parametrize("q", ["aguna", "hotel", "vila", "crvena stena", "%", "!!!"])
def test_bez_pogotka_je_prazno(client: TestClient, q: str) -> None:
    _ingest(client, "Prva")
    assert _suggest(client, q) == []


def test_tacno_pa_pocetak_pa_rec_pa_slicno(client: TestClient) -> None:
    names = ("Amarina", "Vila Marinq", "Vila Nova Marina", "Marina Star", "Marina Ada", "Marina")
    for name in names:
        _ingest(client, f"P {name}", AccommodationIn(name=name))
    assert _names(client, "marina") == [
        "Marina",
        "Marina Ada",
        "Marina Star",
        "Vila Nova Marina",
        "Vila Marinq",
        "Amarina",
    ]


@pytest.mark.parametrize("q", ["zaharla", "захарла", "vila zaharla", "lasi"])
def test_greska_u_jednoj_reci_imena(client: TestClient, q: str) -> None:
    """Agencija u ime upisuje i mesto, pa celo ime nije slično upisanoj reči."""
    _ingest(client, "Prva", AccommodationIn(name="Vila Zaharula, Lassi"))
    assert [(a["name"], a["similar"]) for a in _suggest(client, q)] == [
        ("Vila Zaharula, Lassi", True)
    ]


def test_slicno_celo_ime_je_ispred_slicne_reci(client: TestClient) -> None:
    for name in ("Amazon Marinna Beach", "Marinna"):
        _ingest(client, name, AccommodationIn(name=name))
    assert _names(client, "marina") == ["Marinna", "Amazon Marinna Beach"]


def test_smestaj_koji_ceka_odluku_se_ne_nudi(client: TestClient) -> None:
    # Ime od jedne reči se ne spaja samo, nego čeka vlasnika (ADR 0007).
    sure = _ingest(client, "Prva", AccommodationIn(name="Vila Marijana"))
    waiting = _ingest(client, "Druga", AccommodationIn(name="Vila Marijana"), slug=_SECOND)
    assert waiting != sure
    statuses = _execute(
        "SELECT status FROM accommodation_alias WHERE accommodation_id = %(id)s", id=waiting
    )
    assert [s["status"] for s in statuses] == ["PENDING"]
    assert [a["id"] for a in _suggest(client, "marijana")] == [sure]


def test_odbijeno_ime_se_ne_gleda(client: TestClient) -> None:
    id_ = _ingest(client, "Prva")
    _execute(
        "UPDATE accommodation_alias SET status = 'REJECTED' WHERE accommodation_id = %(id)s", id=id_
    )
    assert _suggest(client, "plava laguna") == []


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE offer SET is_active = FALSE WHERE title = 'Prva'",
        "UPDATE offer SET last_seen_at = now() - interval '97 hours' WHERE title = 'Prva'",
        "UPDATE departure SET gone_at = now() WHERE offer_id ="
        " (SELECT id FROM offer WHERE title = 'Prva')",
        "UPDATE departure SET sold_out_at = now() WHERE offer_id ="
        " (SELECT id FROM offer WHERE title = 'Prva')",
    ],
)
def test_bez_aktivne_ponude_se_ne_nudi(client: TestClient, change: str) -> None:
    _ingest(client, "Prva")
    assert _suggest(client, "plava laguna")
    _execute(change)
    assert _suggest(client, "plava laguna") == []


def test_broj_ponuda_ne_obecava_cenu(client: TestClient) -> None:
    """Broj je uvek zbir onih sa cenom i onih bez nje koje pretraga prijavi."""
    id_ = _ingest(client, "Prva")
    _ingest(client, "Bez cene", slug=_SECOND)
    _execute(
        "DELETE FROM departure_price_index WHERE offer_id ="
        " (SELECT id FROM offer WHERE title = 'Bez cene')"
    )
    assert _suggest(client, "plava laguna")[0]["activeOffers"] == 2
    body = _search(client, accommodationId=id_)
    assert (body["total"], body["unpricedOffers"]) == (1, 1)


def test_prosli_termini_i_sam_prevoz_nisu_aktivna_ponuda(client: TestClient) -> None:
    _ingest(client, "Prva")
    _ingest(client, "Prevoz", slug=_SECOND, product_kind=ProductKind.TRANSPORT)
    _execute(
        "UPDATE offer SET accommodation_id ="
        " (SELECT accommodation_id FROM offer WHERE title = 'Prva') WHERE title = 'Prevoz'"
    )
    assert _suggest(client, "plava laguna")[0]["activeOffers"] == 1
    _today["value"] = _JULY + timedelta(days=1)
    assert _suggest(client, "plava laguna") == []


def test_iskljucen_izvor_se_ne_broji(client: TestClient) -> None:
    _ingest(client, "Prva")
    _ingest(client, "Druga", slug=_SECOND)
    switch = "UPDATE source SET is_enabled = %(on)s WHERE slug = %(slug)s"
    try:
        _execute(switch, on=False, slug=_SECOND)
        assert _suggest(client, "plava laguna")[0]["activeOffers"] == 1
    finally:
        _execute(switch, on=True, slug=_SECOND)


def test_smestaj_sa_vise_imena_izlazi_jednom(client: TestClient) -> None:
    id_ = _ingest(client, "Prva")
    _ingest(client, "Druga", AccommodationIn(name="Laguna Blue"), slug=_SECOND)
    _execute(
        "UPDATE accommodation_alias SET accommodation_id = %(id)s WHERE raw_name = 'Laguna Blue'",
        id=id_,
    )
    assert [a["id"] for a in _suggest(client, "laguna")] == [id_]
    assert [a["id"] for a in _suggest(client, "blue")] == [id_]


def test_najvise_deset_a_neaktivni_ne_zauzimaju_mesto(client: TestClient) -> None:
    for i in range(12):
        _ingest(client, f"Ponuda {i:02}", AccommodationIn(name=f"Vila Zeta {chr(97 + i) * 5}"))
    assert len(_suggest(client, "zeta")) == 10
    _execute("UPDATE offer SET is_active = FALSE WHERE title < 'Ponuda 08' AND title ~ '^Ponuda'")
    assert len(_suggest(client, "zeta")) == 4


def test_dan_je_deo_kljuca_kesa(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi.config import settings
    from travelapi.response_cache import cache

    monkeypatch.setattr(settings, "response_cache_seconds", 1500)
    cache.clear()
    try:
        _ingest(client, "Prva")
        assert _suggest(client, "plava laguna")
        _today["value"] = _JULY + timedelta(days=1)
        assert _suggest(client, "plava laguna") == []
    finally:
        cache.clear()


# ------------------------------------------------------------------------------- pretraga


def test_pretraga_daje_sve_agencije_samo_za_taj_smestaj(client: TestClient) -> None:
    id_ = _ingest(client, "Prva", starts=(_JULY, _JULY + timedelta(days=10)))
    _ingest(client, "Druga", slug=_SECOND)
    _ingest(client, "Tudja", AccommodationIn(name="Vila Crvena Stena"))

    body = _search(client, accommodationId=id_)
    assert {c["title"]: c["matchingDepartures"] for c in body["data"]} == {"Prva": 2, "Druga": 1}
    assert body["total"] == 2
    assert body["accommodation"] == {"id": id_, "name": "Hotel Plava Laguna 4*"}
    assert body["destination"] is None


def test_filteri_vaze_i_uz_smestaj(client: TestClient) -> None:
    later = _JULY + timedelta(days=10)
    id_ = _ingest(client, "Prva", starts=(_JULY, later))
    body = _search(client, accommodationId=id_, dateFrom=later, sortBy="DATE")
    assert [c["departure"]["startDate"] for c in body["data"]] == [later.isoformat()]
    assert _search(client, accommodationId=id_, priceMax=1)["total"] == 0


def test_bez_smestaja_u_zahtevu_polje_je_prazno(client: TestClient) -> None:
    assert _search(client, destinationSlug="hanioti")["accommodation"] is None


def test_nepoznat_smestaj_je_404(client: TestClient) -> None:
    response = client.get("/api/search", params={"accommodationId": 2**62})
    assert (response.status_code, response.json()["code"]) == (404, "accommodation_not_found")


@pytest.mark.parametrize(
    "params",
    [
        {"accommodationId": "0"},
        {"accommodationId": "laguna"},
        {"accommodationId": "1", "destinationSlug": "hanioti"},
        {"accommodationId": "1", "destinationId": "1"},
    ],
)
def test_neispravan_zahtev_je_422(client: TestClient, params: dict[str, str]) -> None:
    assert client.get("/api/search", params=params).status_code == 422


# ------------------------------------------------------------------------- spojen smeštaj


def _join(from_id: int, into_id: int) -> None:
    """Vlasnik potvrđuje da su isti."""
    from travelapi import db
    from travelapi.accommodation.review import confirm_same

    with db.transaction() as conn:
        row = conn.execute(
            """
            INSERT INTO accommodation_proposal (accommodation_id, candidate_id, similarity)
            VALUES (%(from_id)s, %(into_id)s, 1) RETURNING id
            """,
            {"from_id": from_id, "into_id": into_id},
        ).fetchone()
        assert row is not None
        confirm_same(conn, row["id"])


@pytest.mark.database_owner
def test_stari_link_vodi_na_smestaj_u_koji_je_spojen(client: TestClient) -> None:
    names = ("Vila Plava Laguna", "Vila Crvena Stena", "Vila Bela Zora")
    first, second, third = (_ingest(client, n, AccommodationIn(name=n)) for n in names)
    _join(first, second)
    for id_ in (first, second):
        body = _search(client, accommodationId=id_)
        assert body["accommodation"] == {"id": second, "name": "Vila Crvena Stena"}
        assert {c["title"] for c in body["data"]} == set(names[:2])

    _join(second, third)  # i smeštaj u koji je spojen može kasnije da se spoji
    for id_ in (first, second, third):
        body = _search(client, accommodationId=id_)
        assert body["accommodation"] == {"id": third, "name": "Vila Bela Zora"}
        assert body["total"] == 3


# ------------------------------------------------------------------- broj ponuda uz mesto


def _places(client: TestClient, q: str) -> dict[str, int]:
    response = client.get("/api/destinations", params={"q": q})
    assert response.status_code == 200, response.text
    return {d["slug"]: d["activeOffers"] for d in response.json()["data"]}


def test_mesto_nosi_broj_aktivnih_ponuda_sa_podredjenim_mestima(client: TestClient) -> None:
    _ingest(client, "Prva")
    _ingest(client, "Druga", slug=_SECOND)
    _ingest(client, "Prevoz", slug=_SECOND, product_kind=ProductKind.TRANSPORT)
    assert _places(client, "hanioti")["hanioti"] == 2
    # Halkidiki obuhvata Hanioti, kao i pretraga po mestu.
    assert _places(client, "halkidiki")["halkidiki"] == 2
    # Mesto bez ponuda se i dalje nudi, sa nulom (web piše "nema ponuda").
    assert _places(client, "neos marmaras") == {"neos-marmaras": 0}


def test_mesto_ne_broji_prosle_termine_ni_iskljucen_izvor(client: TestClient) -> None:
    _ingest(client, "Prva")
    _ingest(client, "Druga", slug=_SECOND)
    switch = "UPDATE source SET is_enabled = %(on)s WHERE slug = %(slug)s"
    try:
        _execute(switch, on=False, slug=_SECOND)
        assert _places(client, "hanioti")["hanioti"] == 1
    finally:
        _execute(switch, on=True, slug=_SECOND)
    _today["value"] = _JULY + timedelta(days=1)
    assert _places(client, "hanioti")["hanioti"] == 0


def _elsewhere(client: TestClient, place: str) -> None:
    accommodation = AccommodationIn(name=f"Hotel {place}")
    _ingest(client, f"Ponuda {place}", accommodation, destination_raw=place)
    assert _execute(
        "SELECT 1 FROM offer WHERE destination_raw = %(p)s AND destination_id IS NOT NULL", p=place
    )


def test_medju_jednakim_pogocima_prva_su_mesta_sa_ponudama(client: TestClient) -> None:
    before = list(_places(client, "ha"))
    assert before[0] == "hajduszoboslo"
    _ingest(client, "Prva")
    after = _places(client, "ha")
    # Halkidiki ima ponudu preko Haniotija. Redosled ostalih je nepromenjen i sva se i dalje vide.
    first = ["halkidiki", "hanioti"]
    assert list(after) == first + [slug for slug in before if slug not in first]
    assert [slug for slug, offers in after.items() if offers] == first


def test_mesto_sa_isteklim_ponudama_ne_ide_ispred(client: TestClient) -> None:
    before = list(_places(client, "ha"))
    _ingest(client, "Prva")
    _today["value"] = _JULY + timedelta(days=1)
    assert list(_places(client, "ha")) == before


def test_tacno_ime_bez_ponuda_je_ispred_mesta_sa_ponudama(client: TestClient) -> None:
    _elsewhere(client, "Barselona")
    places = _places(client, "bar")
    assert list(places)[:2] == ["bar", "barselona"]
    assert (places["bar"], places["barselona"]) == (0, 1)


def test_pocetak_imena_bez_ponuda_je_ispred_druge_reci_sa_ponudama(client: TestClient) -> None:
    _elsewhere(client, "Ras el Hajma")
    places = list(_places(client, "ha"))
    assert places.index("hanioti") < places.index("ras-el-hajma") < places.index("mora-halom")


def test_deset_mesta_bez_ponuda_ne_istiskuje_mesto_sa_ponudama(client: TestClient) -> None:
    """Na "b" imena više od deset mesta počinju tim slovom, a Vrnjačkoj Banji tek druga reč."""
    before = _places(client, "b")
    assert len(before) == 10
    assert not before.keys() & {"budva", "vrnjacka-banja"}
    _elsewhere(client, "Budva")
    _elsewhere(client, "Vrnjačka Banja")
    after = _places(client, "b")
    assert len(after) == 10
    assert next(iter(after)) == "budva"
    assert list(after)[-1] == "vrnjacka-banja"  # i dalje slabiji pogodak, ali se vidi


def test_deset_mesta_sa_ponudama_ne_istiskuje_tacno_ime(client: TestClient) -> None:
    alias = "SELECT id, 'b', 'b', 'CONFIRMED' FROM destination WHERE slug = 'mora-halom'"
    try:
        _execute(
            f"INSERT INTO destination_alias (destination_id, raw_name, normalized, status) {alias}"
        )
        others = ["Budva", "Bečići", "Bansko", "Berlin", "Barselona", "Bugarska", "Bali", "Beč"]
        for place in [*others, "Bangkok", "Beograd"]:
            _elsewhere(client, place)
        places = _places(client, "b")
        assert len(places) == 10
        assert next(iter(places.items())) == ("mora-halom", 0)
        assert all(offers for slug, offers in places.items() if slug != "mora-halom")
    finally:
        _execute("DELETE FROM destination_alias WHERE normalized = 'b'")


def test_kod_slicnih_imena_slicnost_je_vaznija_od_ponuda(client: TestClient) -> None:
    """Pogrešno otkucana Banja Luka je prva i kad ponude ima samo Lukovska Banja."""
    _elsewhere(client, "Lukovska Banja")
    assert list(_places(client, "banja luke").items()) == [("banja-luka", 0), ("lukovska-banja", 1)]


def test_deset_slicnih_sa_ponudama_ne_istiskuje_najslicnije(client: TestClient) -> None:
    others = ["Budva", "Bečići", "Bansko", "Berlin", "Barselona", "Bugarska", "Bali", "Beč"]
    others += ["Bangkok", "Beograd"]
    try:
        # Deset manje sličnih imena, sva sa ponudama; najsličnije ima samo mesto bez ponuda.
        for name, letter in zip(others, "abcdefghij", strict=True):
            _alias(name, f"qzwxcvb{letter}")
        _alias("Mora Halom", "qzwxcvbnm")
        for place in others:
            _elsewhere(client, place)
        places = list(_places(client, "qzwxcvbnk").items())
        assert len(places) == 10
        assert places[0] == ("mora-halom", 0)
        assert all(offers for _, offers in places[1:])
    finally:
        _execute("DELETE FROM destination_alias WHERE normalized LIKE 'qzwx%%'")


def _alias(name: str, alias: str) -> None:
    assert _execute(
        """
        INSERT INTO destination_alias (destination_id, raw_name, normalized, status)
        SELECT id, %(alias)s || id, %(alias)s, 'CONFIRMED' FROM destination WHERE name_sr = %(name)s
        RETURNING id
        """,
        name=name,
        alias=alias,
    ), name
