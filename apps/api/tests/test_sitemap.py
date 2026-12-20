"""`GET /api/sitemap`: samo ponude koje mogu da se kupe, i mesta koja ih imaju."""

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
from travelcore.enums import ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "soleazur-grcka"
_START = date(2097, 7, 1)


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings
    from travelapi.search.router import today_in_belgrade

    app.dependency_overrides[today_in_belgrade] = lambda: date(2097, 6, 1)
    yield TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})
    app.dependency_overrides.clear()


def _ingest(client: TestClient, kind: ProductKind = ProductKind.PACKAGE) -> int:
    offer = OfferIn(
        source_slug=_SLUG,
        external_id="mapa-1",
        product_kind=kind,
        title="Mapa sajta, Hanioti",
        url="https://soleazur.rs/mapa/1",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name="Vila Mape Sajta", stars=3),
        departures=[
            DepartureIn(
                start_date=_START,
                end_date=_START + timedelta(days=10),
                transport_type=TransportType.BUS,
                prices=[PriceIn(room_code="1/2", amount=Decimal("100"))],
            )
        ],
    )
    run_id = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text
    return int(_execute("SELECT id FROM offer WHERE external_id = 'mapa-1'")[0]["id"])


def _execute(query: str) -> list[dict[str, Any]]:
    """Priprema testa radi pod vlasnikom baze: API nema sva ova prava."""
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query.encode())
        return cursor.fetchall() if cursor.description else []


def _sitemap(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/sitemap")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_aktivna_ponuda_i_sva_mesta_iznad_nje(client: TestClient) -> None:
    offer_id = _ingest(client)
    body = _sitemap(client)
    assert [(o["offerId"], o["slug"]) for o in body["offers"]] == [
        (offer_id, _execute(f"SELECT slug FROM offer WHERE id = {offer_id}")[0]["slug"])
    ]
    assert body["offers"][0]["updatedAt"]
    assert {"hanioti", "halkidiki", "grcka"} <= set(body["destinations"])
    assert "sarti" not in body["destinations"]  # drugo mesto na Halkidikiju, bez ponuda


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE departure SET start_date = '2097-05-01', end_date = '2097-05-11'",
        "UPDATE departure SET gone_at = now()",
        "UPDATE departure SET is_available = FALSE, sold_out_at = now()",
        "UPDATE offer SET is_active = FALSE",
        "UPDATE offer SET last_seen_at = now() - interval '97 hours'",
    ],
)
def test_sto_ne_moze_da_se_kupi_nije_u_mapi(client: TestClient, change: str) -> None:
    offer_id = _ingest(client)
    column = "offer_id" if "departure" in change else "id"
    _execute(f"{change} WHERE {column} = {offer_id}")
    assert _sitemap(client) == {"destinations": [], "offers": []}


def test_iskljucen_izvor_nije_u_mapi(client: TestClient) -> None:
    _ingest(client)
    _execute(f"UPDATE source SET is_enabled = FALSE WHERE slug = '{_SLUG}'")
    try:
        assert _sitemap(client) == {"destinations": [], "offers": []}
    finally:
        _execute(f"UPDATE source SET is_enabled = TRUE WHERE slug = '{_SLUG}'")


def test_sam_prevoz_nije_u_mapi(client: TestClient) -> None:
    _ingest(client, ProductKind.TRANSPORT)
    assert _sitemap(client) == {"destinations": [], "offers": []}


def test_mapa_ima_granicu(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _ingest(client)
    monkeypatch.setattr("travelapi.offer.sitemap.MAX_OFFERS", 0)
    assert _sitemap(client)["offers"] == []
