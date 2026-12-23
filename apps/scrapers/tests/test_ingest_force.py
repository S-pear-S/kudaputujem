"""`force` pri zatvaranju kruga traži i ADMIN ključ (bezbednost-v2 B2, ZADATAK 115).

Mreža je presretnuta u transportu: proverava se šta bi API stvarno dobio.
"""

from __future__ import annotations

import httpx
import pytest
from travelcore.models import RunSummary

from travelscrape.core.ingest import IngestClient
from travelscrape.core.settings import Settings


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    requests: list[httpx.Request] = []

    def handle(_transport: object, request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"status": "OK"})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    return requests


def _finish(force: bool, admin_api_key: str | None) -> None:
    cfg = Settings(_env_file=None, ingest_api_key="skreper", admin_api_key=admin_api_key)
    summary = RunSummary(run_id=1, source_slug="primer", status="OK", force=force)
    with IngestClient(cfg) as ingest:
        ingest.finish_run(1, summary)


def test_force_salje_admin_kljuc(sent: list[httpx.Request]) -> None:
    _finish(force=True, admin_api_key="operater")
    assert sent[0].headers["X-Admin-Key"] == "operater"
    assert sent[0].headers["X-API-Key"] == "skreper"


def test_bez_force_admin_kljuc_ne_ide(sent: list[httpx.Request]) -> None:
    _finish(force=False, admin_api_key="operater")
    assert "X-Admin-Key" not in sent[0].headers


def test_run_force_bez_admin_kljuca_staje_pre_obilaska(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bez ključa bi API odbio zatvaranje tek posle celog obilaska, a krug bi ostao otvoren."""
    from typer.testing import CliRunner

    from travelscrape import cli

    def reached(*args: object, **kwargs: object) -> None:
        raise AssertionError("obilazak ne sme da krene")

    monkeypatch.setattr(cli.PipelineRunner, "run", reached)
    monkeypatch.setattr(cli, "settings", Settings(_env_file=None, contact_email="a@kudaputujem.rs"))

    result = CliRunner().invoke(cli.app, ["run", "soleazur-grcka", "--force"])

    assert result.exit_code == 1
    assert "SCRAPER_ADMIN_API_KEY" in result.output
