"""Krug koji je pao i serija poslata dvaput (`docs/design/osvezavanje-v1.md`, odeljak 4)."""

from __future__ import annotations

import os
from datetime import date
from decimal import Decimal
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from travelcore.enums import ProductKind
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "oktopod-grcka"


@pytest.fixture
def client() -> TestClient:
    from travelapi.app import app
    from travelapi.config import settings

    # `force` traži i ADMIN ključ (bezbednost-v2 B2); ovi testovi rade kao operater.
    headers = {"X-Api-Key": settings.ingest_api_key, "X-Admin-Key": settings.admin_api_key}
    return TestClient(app, headers=headers)


def _query(query: str, **args: Any) -> list[dict[str, Any]]:
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        return conn.execute(query, args).fetchall()


def _offers(numbers: range) -> list[OfferIn]:
    return [
        OfferIn(
            source_slug=_SLUG,
            external_id=f"pad-{n}",
            product_kind=ProductKind.PACKAGE,
            title=f"Ponuda pre pada {n}",
            url=f"https://www.oktopod.rs/sr/putovanje/pad/{n}",
            destination_raw="Hanioti",
            accommodation=AccommodationIn(name=f"Smeštaj pre pada {n}"),
            departures=[
                DepartureIn(
                    start_date=date(2099, 7, 1),
                    end_date=date(2099, 7, 11),
                    prices=[PriceIn(room_code="1/2", amount=Decimal(100))],
                )
            ],
        )
        for n in numbers
    ]


def _start(client: TestClient) -> int:
    response = client.post("/internal/runs", json={"source_slug": _SLUG})
    assert response.status_code == 200, response.text
    run_id: int = response.json()["run_id"]
    return run_id


def _send(
    client: TestClient, run_id: int, offers: list[OfferIn], key: str | None = None
) -> httpx.Response:
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=offers, batch_key=key)
    body = batch.model_dump(mode="json")
    response: httpx.Response = client.post("/internal/ingest/offers", json=body)
    return response


def _finish(client: TestClient, run_id: int, **body: object) -> httpx.Response:
    url = f"/internal/runs/{run_id}/finish"
    response: httpx.Response = client.post(url, json={"status": "OK", **body})
    return response


def _run(run_id: int) -> dict[str, Any]:
    return _query("SELECT * FROM crawl_run WHERE id = %(id)s", id=run_id)[0]


def _active() -> int:
    query = "SELECT count(*) AS n FROM offer WHERE external_id LIKE 'pad-%%' AND is_active"
    active: int = _query(query)[0]["n"]
    return active


def test_sledece_pokretanje_zatvara_krug_koji_je_pao(client: TestClient) -> None:
    good = _start(client)
    _send(client, good, _offers(range(30)), "0")
    assert _finish(client, good, force=True).json()["status"] == "OK"

    crashed = _start(client)
    _send(client, crashed, _offers(range(10)), "0")  # posle prve serije proces pada

    again = _start(client)
    closed = _run(crashed)
    assert (closed["status"], closed["items_unchanged"]) == ("FAILED", 10)
    assert closed["finished_at"] is not None
    assert "prekinut" in closed["error_message"]
    assert _run(good)["status"] == "OK"
    assert _active() == 30  # ni jedna od 20 neviđenih nije ugašena

    for number, offers in enumerate((range(15), range(15, 30))):
        assert _send(client, again, _offers(offers), str(number)).json()["unchanged"] == 15
    assert _finish(client, again).json() | {"message": ""} == {
        "run_id": again, "status": "OK", "items_expired": 0, "message": "",
    }


def test_tudj_krug_se_ne_zatvara(client: TestClient) -> None:
    other = client.post("/internal/runs", json={"source_slug": "soleazur-grcka"}).json()["run_id"]
    _start(client)
    assert _run(other)["status"] == "RUNNING"


def test_zatvoren_krug_vise_ne_prima_nista(client: TestClient) -> None:
    """Stari proces koji je ipak preživeo ne sme da gasi ponude pored novog kruga."""
    old = _start(client)
    _start(client)
    for response in (_send(client, old, _offers(range(1)), "0"), _finish(client, old, force=True)):
        assert (response.status_code, response.json()["code"]) == (409, "run_closed")
    assert _active() == 0


def test_serija_za_tudj_krug_se_odbija(client: TestClient) -> None:
    other = client.post("/internal/runs", json={"source_slug": "soleazur-grcka"}).json()["run_id"]
    assert _send(client, other, _offers(range(1))).status_code == 404
    assert _active() == 0


def test_ista_serija_se_broji_jednom(client: TestClient) -> None:
    run_id = _start(client)
    first = _send(client, run_id, _offers(range(5)), "0").json()
    assert first["created"] == 5
    assert _send(client, run_id, _offers(range(5)), "0").json() == first

    second = _send(client, run_id, _offers(range(5, 8)), "1").json()
    assert second["created"] == 3
    run = _run(run_id)
    assert (run["items_created"], run["items_unchanged"]) == (8, 0)
    assert len(_query("SELECT id FROM offer WHERE external_id LIKE 'pad-%%'")) == 8


def test_serija_prekinuta_na_pola_se_nastavlja(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """API je pao posle tri ponude: ponovljena serija ih zatiče, a broji se samo ona."""
    from travelapi.ingest import writer

    run_id = _start(client)
    write, written = writer.write, 0

    def dies_after_three(*args: Any) -> writer.WriteResult:
        nonlocal written
        written += 1
        if written > 3:
            raise RuntimeError("API pada")
        return write(*args)

    monkeypatch.setattr(writer, "write", dies_after_three)
    with pytest.raises(RuntimeError, match="API pada"):
        _send(client, run_id, _offers(range(5)), "0")
    monkeypatch.setattr(writer, "write", write)

    result = _send(client, run_id, _offers(range(5)), "0").json()
    assert (result["created"], result["unchanged"]) == (2, 3)
    run = _run(run_id)
    assert run["items_created"] + run["items_unchanged"] == 5


def test_isti_kljuc_sa_drugim_ponudama_se_odbija(client: TestClient) -> None:
    run_id = _start(client)
    _send(client, run_id, _offers(range(5)), "0")
    assert _send(client, run_id, _offers(range(6)), "0").status_code == 409
