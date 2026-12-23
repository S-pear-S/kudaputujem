"""Pauza izvora koji nas je odbio, uzbuna, ručno skidanje i dnevni zbir."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from travelapi import alerts
from travelapi.alerts import Alert
from travelapi.crawl import health, pause
from travelapi.crawl.pause import pause_length

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_SLUG = "oktopod-grcka"
_OTHER = "soleazur-grcka"
_DAY = timedelta(days=1)


def _source() -> dict[str, Any]:
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        row = conn.execute("SELECT * FROM source WHERE slug = %s", (_SLUG,)).fetchone()
    assert row is not None
    return row


def _update(assignments: str) -> None:
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(f"UPDATE source SET {assignments} WHERE slug = '{_SLUG}'".encode())


@pytest.fixture(autouse=True)
def clean_source() -> Iterator[None]:
    clean = "paused_until = NULL, pause_reason = NULL, blocked_times = 0, alert_state = NULL"
    _update(clean)
    yield
    _update(clean)


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[Alert]:
    alerts_sent: list[Alert] = []
    monkeypatch.setitem(alerts._CHANNELS, "log", alerts_sent.append)
    return alerts_sent


@pytest.fixture
def client() -> TestClient:
    from travelapi.app import app
    from travelapi.config import settings

    # `force` traži i ADMIN ključ (bezbednost-v2 B2); ovi testovi rade kao operater.
    headers = {"X-Api-Key": settings.ingest_api_key, "X-Admin-Key": settings.admin_api_key}
    return TestClient(app, headers=headers)


def _crawl(client: TestClient, **body: Any) -> None:
    run = client.post("/internal/runs", json={"source_slug": _SLUG})
    assert run.status_code == 200, run.text
    finished = client.post(f"/internal/runs/{run.json()['run_id']}/finish", json=body)
    assert finished.status_code == 200, finished.text


def _blocked(client: TestClient, status: int = 403, retry_after_s: int | None = None) -> None:
    block = {"status": status, "retry_after_s": retry_after_s}
    _crawl(client, status="FAILED", error_message="odbijeni smo", site_block=block)


def _pause_expired() -> None:
    _update("paused_until = now() - interval '1 minute'")


def _pause_left() -> timedelta:
    left: timedelta = _source()["paused_until"] - datetime.now(UTC)
    return left


@pytest.mark.parametrize(
    ("times", "retry_after_s", "expected"),
    [
        (1, None, _DAY),
        (2, None, 2 * _DAY),
        (3, None, 4 * _DAY),
        (4, None, 7 * _DAY),
        (500, None, 7 * _DAY),
        (1, 60, _DAY),
        (1, 10 * 86400, 10 * _DAY),
        (1, 999_999_999, 30 * _DAY),
    ],
)
def test_duzina_pauze(times: int, retry_after_s: int | None, expected: timedelta) -> None:
    assert pause_length(times, retry_after_s) == expected


def test_odbijanje_pauzira_i_krug_ne_moze_da_krene(client: TestClient) -> None:
    _blocked(client, 429, 3600)
    assert _DAY - timedelta(minutes=1) < _pause_left() <= _DAY

    answer = client.get("/internal/sources").json()
    assert answer["source_slugs"] == [_OTHER]
    [paused] = answer["paused"]
    assert paused["source_slug"] == _SLUG
    assert "429, traži pauzu od 3600 s; pauza do " in paused["reason"]

    refused = client.post("/internal/runs", json={"source_slug": _SLUG})
    assert (refused.status_code, refused.json()["code"]) == (409, "source_paused")


def test_svako_sledece_odbijanje_udvostrucuje(client: TestClient) -> None:
    for days in (1, 2, 4, 7, 7):
        _blocked(client)
        assert _pause_left() == pytest.approx(days * _DAY, abs=timedelta(minutes=1))
        _pause_expired()
    assert client.get("/internal/sources").json()["paused"] == []


def test_samo_odgovor_sajta_brise_broj_odbijanja(client: TestClient) -> None:
    _blocked(client)
    _pause_expired()
    _crawl(client, status="FAILED", error_message="timeout")
    source = _source()
    assert (source["paused_until"], source["blocked_times"]) == (None, 1)
    _blocked(client)
    assert _source()["blocked_times"] == 2
    _pause_expired()
    _crawl(client, status="OK", force=True)
    source = _source()
    assert (source["paused_until"], source["blocked_times"]) == (None, 0)


def test_uzbuna_kaze_zasto_i_do_kada(client: TestClient, sent: list[Alert]) -> None:
    _blocked(client, 403)
    [first] = sent
    assert first.subject == f"Izvor {_SLUG}: FAILING"
    assert "sajt nas je odbio: 403; pauza do " in first.body
    assert "krug je pao" not in first.body  # isti događaj, ne javlja se dvaput

    health.main(["--notify"])
    _pause_expired()
    health.main(["--notify"])
    assert len(sent) == 1  # ni kraj pauze nije nova vest

    _blocked(client, 403)
    assert "2. put zaredom" in sent[1].body
    _pause_expired()
    _crawl(client, status="OK", force=True)
    assert [alert.subject for alert in sent[2:]] == [f"Ponovo radi izvor {_SLUG}"]


@pytest.mark.database_owner  # pauzu ručno skida komanda koju pokreće vlasnik
def test_rucno_skidanje_pauze(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    _blocked(client)
    assert pause.main([]) == 0
    assert f"{_SLUG}: sajt nas je odbio: 403; pauza do " in capsys.readouterr().out
    assert pause.main(["--resume", _SLUG]) == 0
    source = _source()
    assert (source["paused_until"], source["blocked_times"]) == (None, 0)
    _crawl(client, status="OK", force=True)

    assert pause.main(["--resume", _SLUG]) == 1
    assert pause.main(["--resume", "nema-ga"]) == 1
    assert "nije pauziran" in capsys.readouterr().err


def test_dnevni_zbir_ide_i_kad_je_sve_u_redu(client: TestClient, sent: list[Alert]) -> None:
    client.post("/internal/health")
    client.post("/internal/health")
    assert [alert.subject for alert in sent] == ["Dnevni zbir: izvora 2, sa problemom 0"] * 2
    assert not sent[0].is_problem

    _blocked(client)
    client.post("/internal/health")
    summary = sent[-1]
    assert summary.subject == "Dnevni zbir: izvora 2, sa problemom 1"
    assert _SLUG in summary.body
    assert _OTHER in summary.body
    assert "sajt nas je odbio: 403" in summary.body


def test_kvar_slanja_zbira_ne_obara_dnevni_krug(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_: Alert) -> None:
        raise OSError("kanal ne radi")

    monkeypatch.setitem(alerts._CHANNELS, "log", broken)
    assert client.post("/internal/health").status_code == 200


def test_zbir_se_vidi_u_logu_i_nije_greska(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Ispod WARNING uvicorn ne ispisuje naše zapise, a ERROR bi svaki dan išao u Sentry."""
    client.post("/internal/health")
    [record] = [r for r in caplog.records if "Dnevni zbir" in r.getMessage()]
    assert record.levelno == logging.WARNING
