"""Predlozi uz prazan rezultat pretrage (ZADATAK 128, ADR 0006 tačka 35).

Svaki predlog se proverava i preko stranice na koju vodi: broj uz predlog mora biti `total` te
pretrage. Adresu gradi `_opened` isto kao web (`apps/web/lib/suggestions.ts`).
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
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

_SLUG = "soleazur-grcka"
_TODAY = date(2097, 2, 3)
_FILTER_KEYS = ("priceMin", "priceMax", "nightsMin", "nightsMax", "boardType", "transportType")
_today = {"value": _TODAY}


def _july(day: int) -> date:
    return date(2097, 7, day)


def _execute(query: str, **args: Any) -> list[dict[str, Any]]:
    """Čitanje i čišćenje rade pod vlasnikom baze."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query, args)
        return cursor.fetchall() if cursor.description else []


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.search.router import today_in_belgrade

    _today["value"] = _TODAY
    _execute("DELETE FROM search_miss WHERE day = %(day)s", day=_TODAY)
    app.dependency_overrides[today_in_belgrade] = lambda: _today["value"]
    yield TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})
    app.dependency_overrides.clear()
    _execute("DELETE FROM search_miss WHERE day = %(day)s", day=_TODAY)


def _offer(
    name: str,
    place: str,
    start: date,
    transport: TransportType = TransportType.BUS,
    board: BoardType = BoardType.HB,
) -> OfferIn:
    return OfferIn(
        source_slug=_SLUG,
        external_id=f"predlog-{name.lower().replace(' ', '-')}",
        product_kind=ProductKind.PACKAGE,
        title=name,
        url="https://soleazur.rs/ponuda",
        destination_raw=place,
        accommodation=AccommodationIn(name=name, kind=AccommodationKind.VILLA),
        transport_type=transport,
        board_type=board,
        departures=[
            DepartureIn(
                start_date=start,
                end_date=start + timedelta(days=10),
                transport_type=transport,
                board_type=board,
                prices=[
                    PriceIn(
                        room_code="1/2+1", capacity_adults=2, capacity_extra=1, amount=Decimal(100)
                    )
                ],
            )
        ],
    )


@pytest.fixture
def ingest(client: TestClient) -> Callable[..., None]:
    def run(*offers: OfferIn) -> None:
        run_id = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
        batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=list(offers))
        result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
        assert result.json()["failed"] == 0, result.text

    return run


def _suggestions(client: TestClient, params: dict[str, str]) -> Any:
    response = client.get("/api/search/suggestions", params=params)
    assert response.status_code == 200, response.text
    return response


def _opened(params: dict[str, str], suggestion: dict[str, Any]) -> dict[str, str]:
    """Upit stranice na koju predlog vodi: tražena pretraga sa jednom izmenom."""
    query = dict(params)
    kind = suggestion["kind"]
    if kind == "DATES":
        query.pop("flexibleDates", None)
        for key in ("dateFrom", "dateTo"):
            query.pop(key, None)
            if suggestion[key]:
                query[key] = suggestion[key]
    elif kind == "AREA":
        query.pop("destinationId", None)
        query["destinationSlug"] = suggestion["destination"]["slug"]
    elif kind == "TRANSPORT":
        query["transportMode"] = suggestion["transportMode"]
        query.pop("transportType", None)
        if suggestion["transportType"]:
            query["transportType"] = suggestion["transportType"]
    else:
        assert kind == "NO_FILTERS"
        for key in _FILTER_KEYS:
            query.pop(key, None)
    return query


def _checked(client: TestClient, **params: str) -> list[dict[str, Any]]:
    """Predlozi, uz proveru da je svaki broj jednak broju na stranici na koju vodi."""
    body = _suggestions(client, params).json()
    assert body["complete"] is True
    for suggestion in body["suggestions"]:
        page = client.get("/api/search", params=_opened(params, suggestion))
        assert page.status_code == 200, page.text
        assert page.json()["total"] == suggestion["offers"] > 0, suggestion
    suggestions: list[dict[str, Any]] = body["suggestions"]
    return suggestions


def _short(suggestions: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    """Vrsta, broj i ono što predlog menja."""
    shown: list[tuple[Any, ...]] = []
    for s in suggestions:
        if s["kind"] == "DATES":
            shown.append(("DATES", s["offers"], s["dateFrom"], s["dateTo"]))
        elif s["kind"] == "AREA":
            shown.append(("AREA", s["offers"], s["destination"]["slug"]))
        elif s["kind"] == "TRANSPORT":
            shown.append(("TRANSPORT", s["offers"], s["transportMode"], s["transportType"]))
        else:
            shown.append((s["kind"], s["offers"]))
    return shown


_PARTIES = [{}, {"children": "1"}]


@pytest.mark.parametrize("party", _PARTIES)
def test_dan_ranije_ili_kasnije(
    client: TestClient, ingest: Callable[..., None], party: dict[str, str]
) -> None:
    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    day = str(_july(12))
    found = _checked(client, destinationSlug="pefkohori", dateFrom=day, dateTo=day, **party)
    assert _short(found) == [("DATES", 1, "2097-07-11", "2097-07-13")]


@pytest.mark.parametrize("party", _PARTIES)
def test_tri_dana_kad_ni_dan_ranije_ni_kasnije_nema(
    client: TestClient, ingest: Callable[..., None], party: dict[str, str]
) -> None:
    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    day = str(_july(14))
    found = _checked(client, destinationSlug="pefkohori", dateFrom=day, dateTo=day, **party)
    assert _short(found) == [("DATES", 1, "2097-07-11", "2097-07-17")]


def test_samo_jedna_granica_datuma_ostaje_jedna(
    client: TestClient, ingest: Callable[..., None]
) -> None:
    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    found = _checked(client, destinationSlug="pefkohori", dateFrom=str(_july(12)))
    assert _short(found) == [("DATES", 1, "2097-07-11", None)]
    found = _checked(client, destinationSlug="pefkohori", dateTo=str(_july(10)))
    assert _short(found) == [("DATES", 1, None, "2097-07-11")]


def test_uz_ukljucen_dan_odmah_tri_dana(
    client: TestClient, ingest: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Link nosi obične datume, bez flexibleDates: inače bi opseg bio +/- 4."""
    from travelapi.search import service

    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    windows = _spy(monkeypatch, service, lambda p: (p.date_from, p.date_to, p.flexible_dates))
    day = str(_july(14))
    params = {"destinationSlug": "pefkohori", "dateFrom": day, "dateTo": day}
    found = _checked(client, **params, flexibleDates="true")
    assert _short(found) == [("DATES", 1, "2097-07-11", "2097-07-17")]
    assert windows[0] == (_july(11), _july(17), False)


def test_bez_datuma_nema_predloga_za_datume(
    client: TestClient, ingest: Callable[..., None]
) -> None:
    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    found = _checked(client, destinationSlug="pefkohori", transportType="PLANE")
    assert _short(found) == [("TRANSPORT", 1, "AGENCY", None)]


@pytest.mark.parametrize(
    ("places", "area"),
    [
        (["Pefkohori", "Kefalonija"], "halkidiki"),  # najbliže mesto, ne cela Grčka
        (["Kefalonija"], "grcka"),
    ],
)
def test_najblize_nadredjeno_mesto_sa_ponudama(
    client: TestClient, ingest: Callable[..., None], places: list[str], area: str
) -> None:
    ingest(*[_offer(f"Vila {place}", place, _july(11)) for place in places])
    found = _checked(client, destinationSlug="hanioti")
    assert [(s[0], s[2]) for s in _short(found)] == [("AREA", area)]


def test_mesto_po_id_isto_kao_po_slugu(client: TestClient, ingest: Callable[..., None]) -> None:
    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    [row] = _execute("SELECT id FROM destination WHERE slug = 'hanioti'")
    found = _checked(client, destinationId=str(row["id"]))
    assert _short(found) == [("AREA", 1, "halkidiki")]


@pytest.mark.parametrize("party", _PARTIES)
def test_datumi_i_mesto_zajedno_tim_redom(
    client: TestClient, ingest: Callable[..., None], party: dict[str, str]
) -> None:
    ingest(
        _offer("Vila Hanioti", "Hanioti", _july(13)),
        _offer("Vila Pefko", "Pefkohori", _july(11)),
    )
    day = str(_july(11))
    found = _checked(client, destinationSlug="hanioti", dateFrom=day, dateTo=day, **party)
    assert _short(found) == [
        ("DATES", 1, "2097-07-08", "2097-07-14"),
        ("AREA", 1, "halkidiki"),
    ]


def test_drugi_prevoz_samo_kad_datumi_i_mesto_nemaju_nista(
    client: TestClient, ingest: Callable[..., None]
) -> None:
    ingest(
        _offer("Vila Avion", "Pefkohori", _july(11), TransportType.PLANE),
        _offer("Vila Autobus", "Pefkohori", _july(12)),
    )
    day = str(_july(12))
    params = {"destinationSlug": "pefkohori", "dateFrom": day, "dateTo": day}
    # Autobus istog dana bi dao ponudu, ali datumi već imaju avion.
    found = _checked(client, **params, transportType="PLANE")
    assert _short(found) == [("DATES", 1, "2097-07-11", "2097-07-13")]
    found = _checked(client, destinationSlug="pefkohori", transportType="TRAIN")
    assert _short(found) == [("TRANSPORT", 2, "AGENCY", None)]


def test_samostalan_prevoz_vodi_na_prevoz_agencije(
    client: TestClient, ingest: Callable[..., None]
) -> None:
    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    day = str(_july(11))
    found = _checked(
        client, destinationSlug="pefkohori", dateFrom=day, dateTo=day, transportMode="OWN"
    )
    assert _short(found) == [("TRANSPORT", 1, "AGENCY", None)]


def test_prevoz_agencije_nudi_samostalan_prevoz(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Prevoz agencije već obuhvata ponude bez prevoza, pa ovaj predlog u praksi ima nulu i ne
    prikazuje se. Ovde se proverava samo da se traži."""
    from travelapi.search import service

    asked = _spy(monkeypatch, service, lambda p: (p.transport_mode.value, p.transport_type))
    _checked(client, destinationSlug="pefkohori")
    assert ("OWN", None) in asked


def test_bez_filtera_tek_kad_ni_prevoz_nema_nista(
    client: TestClient, ingest: Callable[..., None]
) -> None:
    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    day = str(_july(11))
    dates = {"destinationSlug": "pefkohori", "dateFrom": day, "dateTo": day}
    found = _checked(client, **dates, boardType="AI", nightsMin="12")
    assert _short(found) == [("NO_FILTERS", 1)]
    found = _checked(client, **dates, boardType="HB", transportType="PLANE")
    assert _short(found) == [("TRANSPORT", 1, "AGENCY", None)]
    found = _checked(client, **dates, priceMax="1", currency="RSD")
    assert _short(found) == [("NO_FILTERS", 1)]


def test_bez_ijednog_predloga(client: TestClient, ingest: Callable[..., None]) -> None:
    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    day = str(_july(25))
    assert _checked(client, destinationSlug="kefalonija", dateFrom=day, dateTo=day) == []


def test_ne_nudi_polazak_pre_danas(client: TestClient, ingest: Callable[..., None]) -> None:
    ingest(
        _offer("Vila Prosla", "Pefkohori", _july(11)),
        _offer("Vila Sutra", "Pefkohori", _july(13)),
    )
    _today["value"] = _july(12)
    day = str(_july(11))
    found = _checked(client, destinationSlug="pefkohori", dateFrom=day, dateTo=day)
    assert _short(found) == [("DATES", 1, "2097-07-12", "2097-07-14")]
    # Dan kasnije je još u prošlosti, a tri dana kasnije nije.
    found = _checked(client, destinationSlug="pefkohori", dateTo=str(_july(10)))
    assert _short(found) == [("DATES", 1, None, "2097-07-13")]
    # Ceo prošireni opseg je u prošlosti: predloga za datume nema.
    assert _checked(client, destinationSlug="pefkohori", dateTo=str(_july(8))) == []


def test_najveci_datum_ne_obara_predloge(client: TestClient) -> None:
    from travelapi.search.suggestions import widened

    day = str(date.max - timedelta(days=1))
    assert _checked(client, dateFrom=day, dateTo=day) == []
    assert widened(date.max, date.max, _TODAY, 3) == (date.max - timedelta(days=3), date.max)


def test_za_smestaj_nema_veceg_podrucja(client: TestClient, ingest: Callable[..., None]) -> None:
    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    [row] = _execute(
        "SELECT accommodation_id FROM offer WHERE external_id = 'predlog-vila-pefko'"
    )
    accommodation = str(row["accommodation_id"])
    day = str(_july(12))
    found = _checked(client, accommodationId=accommodation, dateFrom=day, dateTo=day)
    assert _short(found) == [("DATES", 1, "2097-07-11", "2097-07-13")]
    found = _checked(client, accommodationId=accommodation, transportMode="OWN")
    assert _short(found) == [("TRANSPORT", 1, "AGENCY", None)]


def test_nepoznato_mesto(client: TestClient) -> None:
    response = client.get("/api/search/suggestions", params={"destinationSlug": "nema-ga"})
    assert response.status_code == 404
    assert response.json()["code"] == "destination_not_found"


def _spy(
    monkeypatch: pytest.MonkeyPatch,
    service: Any,
    seen: Callable[[Any], Any],
    fail: Callable[[Any], bool] = lambda _: False,
) -> list[Any]:
    """Beleži svaku pretragu; `fail` kaže koja ne stiže u rok."""
    from travelapi.errors import SearchTooBroadError

    real = service.search
    calls: list[Any] = []

    def search(params: Any, today: date, **kwargs: Any) -> Any:
        calls.append(seen(params))
        if fail(params):
            raise SearchTooBroadError
        return real(params, today, **kwargs)

    monkeypatch.setattr(service, "search", search)
    return calls


def test_predlog_koji_ne_stigne_se_izostavlja(
    client: TestClient, ingest: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi.search import service

    ingest(
        _offer("Vila Hanioti", "Hanioti", _july(13)),
        _offer("Vila Pefko", "Pefkohori", _july(11)),
    )
    day = _july(11)
    _spy(monkeypatch, service, lambda p: None, fail=lambda p: p.date_from != day)
    params = {"destinationSlug": "hanioti", "dateFrom": str(day), "dateTo": str(day)}
    response = _suggestions(client, params)
    assert response.json() == {
        "suggestions": [
            {
                "kind": "AREA",
                "offers": 1,
                "dateFrom": None,
                "dateTo": None,
                "destination": response.json()["suggestions"][0]["destination"],
                "transportMode": None,
                "transportType": None,
            }
        ],
        "complete": False,
    }
    assert response.headers["cache-control"] == "no-store"


def test_bez_roka_ne_prelazi_na_prevoz_ni_filtere(
    client: TestClient, ingest: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Datumi i mesto nisu stigli: nula nije poznata, pa nema ni drugog prevoza ni filtera."""
    from travelapi.config import settings
    from travelapi.search import service

    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    monkeypatch.setattr(settings, "search_party_max_solver_seconds", 0)
    asked = _spy(monkeypatch, service, lambda p: (p.transport_type, p.board_type))
    day = str(_july(11))
    params = {
        "destinationSlug": "hanioti",
        "dateFrom": day,
        "dateTo": day,
        "children": "1",
        "transportType": "BUS",
        "boardType": "HB",
    }
    assert _suggestions(client, params).json() == {"suggestions": [], "complete": False}
    assert asked
    assert all(seen == (TransportType.BUS, BoardType.HB) for seen in asked)


def test_zajednicki_rok_za_sve_pretrage(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Svaka pretraga dobija ostatak istog roka, ne svoj pun rok."""
    from travelapi.config import settings
    from travelapi.errors import SearchTooBroadError
    from travelapi.search import service

    clock = {"now": 1000.0}
    monkeypatch.setattr("travelapi.search.suggestions.time.monotonic", lambda: clock["now"])
    given: list[tuple[float | None, Any]] = []

    def search(
        params: Any, today: date, *, timeout: float | None = None, solver_deadline: Any = None
    ) -> Any:
        given.append((timeout, solver_deadline))
        clock["now"] += 1
        if clock["now"] > 1003:
            raise SearchTooBroadError
        return type("Found", (), {"total": 0})()

    monkeypatch.setattr(service, "search", search)
    monkeypatch.setattr(settings, "public_query_timeout_seconds", 5)
    monkeypatch.setattr(settings, "search_party_max_solver_seconds", 2)
    day = str(_july(11))
    response = _suggestions(client, {"destinationSlug": "hanioti", "dateFrom": day, "dateTo": day})
    assert response.json()["complete"] is False
    assert [timeout for timeout, _ in given] == [5, 4, 3, 2]
    assert {deadline for _, deadline in given} == {1002}


def test_pretraga_postuje_raniji_zajednicki_rok_solvera(
    client: TestClient, ingest: Callable[..., None]
) -> None:
    """Sopstveni rok pretrage još traje, ali zajednički je prošao."""
    import time

    from travelapi.errors import SearchTooBroadError
    from travelapi.search import service
    from travelapi.search.models import SearchParams

    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    params = SearchParams.model_validate({"destinationSlug": "pefkohori", "children": 1})
    assert service.search(params, _TODAY, solver_deadline=time.monotonic() + 60).total == 1
    with pytest.raises(SearchTooBroadError):
        service.search(params, _TODAY, solver_deadline=time.monotonic() - 1)


def test_nepotpun_odgovor_se_ne_kesira_a_potpun_da(
    client: TestClient, ingest: Callable[..., None], monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi.config import settings
    from travelapi.response_cache import cache
    from travelapi.search import service

    monkeypatch.setattr(settings, "response_cache_seconds", 1500)
    monkeypatch.setattr(settings, "response_cache_check_seconds", 0)
    cache.clear()
    try:
        ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
        params = {"destinationSlug": "hanioti"}
        broken = {"on": True}
        calls = _spy(monkeypatch, service, lambda p: p, fail=lambda p: broken["on"])
        assert _suggestions(client, params).json()["complete"] is False
        broken["on"] = False
        first = _suggestions(client, params)
        assert _short(first.json()["suggestions"]) == [("AREA", 1, "halkidiki")]
        assert first.headers["cache-control"].startswith("public")
        before = len(calls)
        # Druga strana i drugi redosled imaju iste predloge, iz keša.
        again = _suggestions(client, {**params, "page": "3", "sortBy": "DATE"})
        assert again.content == first.content
        assert len(calls) == before
    finally:
        cache.clear()


def test_predlozi_ne_upisuju_pretragu_bez_rezultata(
    client: TestClient, ingest: Callable[..., None]
) -> None:
    def misses() -> list[dict[str, Any]]:
        return _execute("SELECT searches FROM search_miss WHERE day = %(day)s", day=_TODAY)

    ingest(_offer("Vila Pefko", "Pefkohori", _july(11)))
    _checked(client, destinationSlug="hanioti")
    assert misses() == []
    # Ista pretraga bez rezultata se broji: brojač radi, samo ga predlozi ne zovu.
    client.get("/api/search", params={"destinationSlug": "hanioti"})
    assert misses() == [{"searches": 1}]
