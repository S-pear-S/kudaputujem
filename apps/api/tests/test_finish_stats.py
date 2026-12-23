"""`stats` na kraju kruga ne sme da prepiše ono što u `crawl_run.stats` piše sam API
(bezbednost-v2 B5, ZADATAK 123): `batches` (ishod serija), `metrics` (zbir koji sledeći krug
poredi) i `failed_pages`. Takav zahtev se odbija kao svaki neispravan zahtev na /internal (400
`validation_failed`, search-v1.md), a krug ostaje otvoren.
"""

from __future__ import annotations

import os
from typing import Any

import pytest
from fastapi.testclient import TestClient
from travelcore.models import IngestBatch, RunMetrics, RunSummary

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "soleazur-grcka"


@pytest.fixture
def client() -> TestClient:
    from travelapi.app import app
    from travelapi.config import settings

    return TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})


def _start(client: TestClient) -> int:
    response = client.post("/internal/runs", json={"source_slug": _SLUG})
    assert response.status_code == 200, response.text
    run_id: int = response.json()["run_id"]
    return run_id


def _run(run_id: int) -> dict[str, Any]:
    from travelapi import db

    with db.ingest_role(), db.transaction() as conn:
        row = conn.execute(
            "SELECT status, stats FROM crawl_run WHERE id = %(id)s", {"id": run_id}
        ).fetchone()
    assert row is not None
    return dict(row)


@pytest.mark.parametrize("key", ["batches", "metrics", "failed_pages"])
def test_kljuc_koji_pise_api_se_odbija_a_krug_ostaje_otvoren(
    client: TestClient, key: str
) -> None:
    run_id = _start(client)
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=[], batch_key="1")
    assert client.post("/internal/ingest/offers", json=batch.model_dump(mode="json")).is_success
    before = _run(run_id)

    response = client.post(
        f"/internal/runs/{run_id}/finish",
        json={"status": "OK", "stats": {"skreper": 1, key: {"1": "lazno"}}},
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "validation_failed"
    assert key in response.json()["details"]["stats"]
    assert _run(run_id) == before
    assert before["status"] == "RUNNING"
    closed = client.post(f"/internal/runs/{run_id}/finish", json={"status": "OK"})
    assert closed.status_code == 200, closed.text


def test_pravi_kraj_kruga_iz_skrepera_prolazi(client: TestClient) -> None:
    """Skreper šalje `RunSummary` (travelcore), u kome `stats` ne postoji."""
    run_id = _start(client)
    summary = RunSummary(
        run_id=run_id,
        source_slug=_SLUG,
        status="OK",
        pages_fetched=12,
        failed_pages=["https://soleazur.rs/pala-strana"],
        items_found=0,
        items_created=0,
        items_updated=0,
        items_unchanged=0,
        items_failed=0,
        duration_seconds=3.5,
        avg_completeness=0.0,
        error_message=None,
        site_block=None,
        force=False,
    )
    response = client.post(f"/internal/runs/{run_id}/finish", json=summary.model_dump(mode="json"))
    assert response.status_code == 200, response.text
    assert _run(run_id)["stats"]["failed_pages"] == ["https://soleazur.rs/pala-strana"]


def test_spisak_rezervisanih_kljuceva_je_ono_sto_api_pise(client: TestClient) -> None:
    """Pun krug kroz /internal: provera, serija sa ključem i kraj. Svaki ključ koji API tada
    upiše u `stats` mora biti na spisku, pa nov ključ ne može da ostane bez zaštite."""
    from travelapi.crawl.models import API_STATS_KEYS

    run_id = _start(client)
    metrics = RunMetrics(offers=0, offers_without_price=0, departures=0, average_price={})
    check = client.post(f"/internal/runs/{run_id}/check", json=metrics.model_dump(mode="json"))
    assert check.status_code == 200, check.text
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=[], batch_key="1")
    assert client.post("/internal/ingest/offers", json=batch.model_dump(mode="json")).is_success
    finish = client.post(f"/internal/runs/{run_id}/finish", json={"status": "OK"})
    assert finish.status_code == 200, finish.text

    assert set(_run(run_id)["stats"]) == API_STATS_KEYS
