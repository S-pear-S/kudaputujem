"""Odlazak na sajt agencije preko `/go/{departure_id}` i broj klikova uz ponudu (ADR 0006)."""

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
from travelcore.enums import BoardType, ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_URL = "https://soleazur.rs/ponuda?id=5&jezik=sr"
# Za izvor čija je adresa https://soleazur.rs.
FOREIGN_LINKS = [
    "https://zlo.rs/ponuda",
    "https://oktopod.rs/ponuda",  # druga agencija
    "https://soleazur.rs.zlo.rs/ponuda",
    "https://zlosoleazur.rs/ponuda",
    "https://zaboravljen.soleazur.rs/ponuda",  # poddomen može da bude napušten pa preuzet
    "https://soleazur.rs@zlo.rs/ponuda",
    "https://zlo.rs\\@soleazur.rs/ponuda",  # pregledač ovo otvara na zlo.rs
    "https://zlo.rs#@soleazur.rs/ponuda",
    "https://soleazur.rs:8443/ponuda",
    "https://soleazur.rs/a\r\nLocation: https://zlo.rs",
    "https://söleazur.rs/ponuda",
]
_JULY = date(2097, 7, 1)
_BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0)"}


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.search.router import today_in_belgrade

    app.dependency_overrides[today_in_belgrade] = lambda: date(2097, 1, 1)
    yield TestClient(
        app,
        headers={"X-Api-Key": settings.ingest_api_key, **_BROWSER},
        follow_redirects=False,
    )
    app.dependency_overrides.clear()


def _visitor(address: str) -> TestClient:
    from travelapi.app import app

    return TestClient(
        app,
        headers=_BROWSER,
        follow_redirects=False,
        client=(address, 50000),
        raise_server_exceptions=False,
    )


def _execute(query: str, **args: Any) -> list[dict[str, Any]]:
    """Priprema testa radi pod vlasnikom baze: API nema sva ova prava."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query, args)
        return cursor.fetchall() if cursor.description else []


def _ingest(client: TestClient, url: str) -> dict[str, Any]:
    """Ponuda sa dva termina."""
    slug = "soleazur-grcka"
    offer = OfferIn(
        source_slug=slug,
        external_id="klik",
        title="Klik ponuda",
        url=url,
        destination_raw="Hanioti",
        product_kind=ProductKind.PACKAGE,
        accommodation=AccommodationIn(name="Vila Plava Laguna"),
        board_type=BoardType.BB,
        transport_type=TransportType.BUS,
        departures=[
            DepartureIn(
                start_date=start,
                end_date=start + timedelta(days=10),
                transport_type=TransportType.BUS,
                prices=[PriceIn(room_code="1/2", amount=Decimal(100), currency="EUR")],
            )
            for start in (_JULY, _JULY + timedelta(days=10))
        ],
    )
    run_id = client.post("/internal/runs", json={"source_slug": slug}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=slug, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    body: dict[str, Any] = result.json()
    return body


@pytest.fixture
def ids(client: TestClient) -> tuple[int, list[int]]:
    """Ponuda sa dva termina: njen `id` i `id` termina."""
    result = _ingest(client, _URL)
    assert result["failed"] == 0, result
    rows = _execute(
        """
        SELECT o.id AS offer_id, d.id FROM offer o JOIN departure d ON d.offer_id = o.id
        WHERE o.title = 'Klik ponuda' ORDER BY d.start_date
        """
    )
    return rows[0]["offer_id"], [row["id"] for row in rows]


def _clicks(offer_id: int) -> list[dict[str, Any]]:
    return _execute("SELECT * FROM offer_click WHERE offer_id = %(id)s ORDER BY id", id=offer_id)


def test_preusmerava_na_adresu_iz_baze_i_broji(
    client: TestClient, ids: tuple[int, list[int]]
) -> None:
    offer_id, (first, _) = ids
    response = client.get(f"/go/{first}")
    assert response.status_code == 302
    assert response.headers["location"] == _URL
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-robots-tag"] == "noindex, nofollow"
    assert "set-cookie" not in response.headers
    (click,) = _clicks(offer_id)
    assert click["departure_id"] == first


def test_belezi_se_samo_vreme_i_ponuda(client: TestClient, ids: tuple[int, list[int]]) -> None:
    offer_id, (first, _) = ids
    client.get(f"/go/{first}")
    (click,) = _clicks(offer_id)
    assert set(click) == {"id", "offer_id", "agency_id", "departure_id", "created_at"}


@pytest.mark.parametrize(
    "extra",
    [
        "?url=https://zlo.rs",
        "?to=//zlo.rs&next=https://zlo.rs&redirect=https://zlo.rs",
        "?id=5#https://zlo.rs",
    ],
)
def test_parametar_ne_menja_odrediste(
    client: TestClient, ids: tuple[int, list[int]], extra: str
) -> None:
    response = client.get(f"/go/{ids[1][0]}{extra}", headers={"Host": "zlo.rs"})
    assert (response.status_code, response.headers["location"]) == (302, _URL)


@pytest.mark.parametrize(
    "path",
    ["/go/https://zlo.rs", "/go//zlo.rs", "/go/zlo.rs", "/go/0", "/go/-1", "/go/" + "9" * 30],
)
def test_adresa_u_putanji_ne_preusmerava(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code in (400, 404)
    assert "location" not in response.headers


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "//zlo.rs", "ftp://soleazur.rs/a", "/a", *FOREIGN_LINKS]
)
def test_adresa_van_agencije_ne_preusmerava(
    client: TestClient, ids: tuple[int, list[int]], url: str
) -> None:
    offer_id, (first, _) = ids
    _execute("UPDATE offer SET url = %(url)s WHERE id = %(id)s", url=url, id=offer_id)
    response = client.get(f"/go/{first}")
    assert response.status_code == 404
    assert "location" not in response.headers
    assert _clicks(offer_id) == []


@pytest.mark.parametrize("url", FOREIGN_LINKS)
def test_ponuda_sa_tudjim_linkom_se_odbija(
    client: TestClient, caplog: pytest.LogCaptureFixture, url: str
) -> None:
    result = _ingest(client, url)
    assert (result["created"], result["failed"]) == (0, 1)
    assert "link ne vodi na sajt agencije" in result["errors"][0]
    assert any("link ne vodi na sajt agencije" in r.getMessage() for r in caplog.records)
    assert _execute("SELECT 1 FROM offer WHERE title = 'Klik ponuda'") == []


@pytest.mark.parametrize(
    "url",
    ["http://soleazur.rs", "https://www.soleazur.rs/a?b=c#d", "https://SoleAzur.rs/vila krf/šta"],
)
def test_link_na_domen_agencije_prolazi(client: TestClient, url: str) -> None:
    assert _ingest(client, url)["failed"] == 0


def test_dodatni_domen_izvora(client: TestClient) -> None:
    url = "https://www.rezervacije-primer.rs/ponuda"
    change = "UPDATE source SET link_domains = %(domains)s WHERE slug = 'soleazur-grcka'"
    _execute(change, domains=["rezervacije-primer.rs"])
    try:
        assert _ingest(client, url)["failed"] == 0
        (departure, *_) = _execute(
            "SELECT d.id FROM departure d JOIN offer o ON o.id = d.offer_id"
            " WHERE o.title = 'Klik ponuda'"
        )
        assert client.get(f"/go/{departure['id']}").headers["location"] == url
    finally:
        _execute(change, domains=[])
    # Kad vlasnik ukloni domen, već upisana ponuda više ne vodi na njega.
    assert client.get(f"/go/{departure['id']}").status_code == 404


@pytest.mark.parametrize(
    "domain", ["", "https://primer.rs", "primer", "Primer.rs", "primer.rs/", "a.rs b", None]
)
def test_neispravan_domen_izvora_ne_moze_da_se_upise(domain: str | None) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        _execute("UPDATE source SET link_domains = %(d)s::text[]", d=[domain])


def test_nepoznat_termin(client: TestClient) -> None:
    assert client.get(f"/go/{2**63 - 1}").status_code == 404


def test_iskljucena_agencija_ne_dobija_posete(
    client: TestClient, ids: tuple[int, list[int]]
) -> None:
    offer_id, (first, _) = ids

    def set_active(value: bool) -> None:
        _execute(
            """
            UPDATE agency SET is_active = %(value)s
            WHERE id = (SELECT agency_id FROM offer WHERE id = %(id)s)
            """,
            value=value,
            id=offer_id,
        )

    set_active(False)
    try:
        assert client.get(f"/go/{first}").status_code == 404
    finally:
        set_active(True)
    assert client.get(f"/go/{first}").status_code == 302


def test_isti_klijent_se_broji_jednom_dnevno(
    ids: tuple[int, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    offer_id, (first, second) = ids
    today = date(2097, 1, 1)
    monkeypatch.setattr("travelapi.click.router.utc_today", lambda: today)
    visitor = _visitor("1.1.1.1")
    # Drugi termin iste ponude i drugi pregledac ne prave nov klik, a preusmeravanje radi.
    assert [visitor.get(f"/go/{id_}").status_code for id_ in (first, first, second)] == [302] * 3
    assert visitor.get(f"/go/{first}", headers={"User-Agent": "Drugi"}).status_code == 302
    assert len(_clicks(offer_id)) == 1

    _visitor("2.2.2.2").get(f"/go/{first}")
    assert len(_clicks(offer_id)) == 2

    # Izmisljeno zaglavlje ne pravi novog posetioca.
    visitor.get(f"/go/{first}", headers={"X-Forwarded-For": "3.3.3.3"})
    assert len(_clicks(offer_id)) == 2

    today = date(2097, 1, 2)
    visitor.get(f"/go/{first}")
    assert len(_clicks(offer_id)) == 3


def test_u_memoriji_nema_adrese_a_so_se_menja_svakog_dana() -> None:
    from travelapi.click.seen import SeenToday

    seen = SeenToday()
    day = date(2097, 1, 1)
    assert seen.is_first("1.2.3.4", 1, day)
    assert not seen.is_first("1.2.3.4", 1, day)
    assert seen.is_first("1.2.3.4", 2, day)
    assert "1.2.3.4" not in repr(vars(seen))
    old = set(seen._seen)
    assert seen.is_first("1.2.3.4", 1, day + timedelta(days=1))
    assert len(seen._seen) == 1
    assert not old & seen._seen


def test_skup_vidjenih_ima_granicu(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Pun skup ne raste dalje: nov klik se ne broji, upozorenje ide jednom (bezbednost-v2 A4).
    Već viđen par i dalje važi kao viđen, a nov dan počinje praznim skupom."""
    from travelapi.click.seen import SeenToday
    from travelapi.config import settings

    monkeypatch.setattr(settings, "seen_max_keys", 2)
    seen, day = SeenToday(), date(2026, 7, 1)
    assert seen.is_first("1.1.1.1", 1, day)
    assert seen.is_first("2.2.2.2", 1, day)
    with caplog.at_level("WARNING", logger="travelapi.click.seen"):
        assert not seen.is_first("3.3.3.3", 1, day)
        assert not seen.is_first("4.4.4.4", 1, day)
    assert len(seen._seen) == 2
    assert len([r for r in caplog.records if "pun" in r.getMessage()]) == 1
    assert not seen.is_first("1.1.1.1", 1, day)
    assert seen.is_first("3.3.3.3", 1, day + timedelta(days=1))


@pytest.mark.parametrize(
    "headers",
    [
        {"User-Agent": "Mozilla/5.0 (compatible; Googlebot/2.1)"},
        {"User-Agent": ""},
        {"Sec-Purpose": "prefetch;prerender"},
        {"Purpose": "prefetch"},
    ],
)
def test_robot_i_ucitavanje_unapred_se_ne_broje(
    client: TestClient, ids: tuple[int, list[int]], headers: dict[str, str]
) -> None:
    offer_id, (first, _) = ids
    assert client.get(f"/go/{first}", headers=headers).status_code == 302
    assert _clicks(offer_id) == []
    client.get(f"/go/{first}")
    assert len(_clicks(offer_id)) == 1


def test_kvar_brojanja_ne_zaustavlja_posetioca(
    client: TestClient, ids: tuple[int, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        raise psycopg.OperationalError("nema mesta na disku")

    monkeypatch.setattr("travelapi.click.service.record", broken)
    response = client.get(f"/go/{ids[1][0]}")
    assert (response.status_code, response.headers["location"]) == (302, _URL)


def test_ogranicenje_zahteva_vazi_i_ovde(
    client: TestClient, ids: tuple[int, list[int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi.config import settings
    from travelapi.rate_limit import limiter

    limiter.reset()
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 2)
    monkeypatch.setattr("travelapi.rate_limit.time.monotonic", lambda: 1000.0)
    codes = [client.get(f"/go/{ids[1][0]}").status_code for _ in range(3)]
    assert codes == [302, 302, 429]


def test_broj_klikova_u_pretrazi_i_na_detaljima(
    client: TestClient, ids: tuple[int, list[int]]
) -> None:
    offer_id, (first, _) = ids

    def shown() -> tuple[int, int]:
        (card,) = client.get("/api/search").json()["data"]
        return card["clicks"], client.get(f"/api/offers/{offer_id}").json()["clicks"]

    assert shown() == (0, 0)
    client.get(f"/go/{first}")
    _visitor("2.2.2.2").get(f"/go/{first}")
    assert shown() == (2, 2)

    # Stariji od 30 dana se ne broje.
    _execute(
        """
        INSERT INTO offer_click (offer_id, agency_id, created_at)
        SELECT id, agency_id, now() - make_interval(days => age)
        FROM offer, unnest(ARRAY[29, 31]) AS age WHERE id = %(id)s
        """,
        id=offer_id,
    )
    assert shown() == (3, 3)


def test_obrisan_termin_ne_brise_klik(client: TestClient, ids: tuple[int, list[int]]) -> None:
    offer_id, (first, _) = ids
    client.get(f"/go/{first}")
    _execute("DELETE FROM departure WHERE id = %(id)s", id=first)
    (click,) = _clicks(offer_id)
    assert click["departure_id"] is None
