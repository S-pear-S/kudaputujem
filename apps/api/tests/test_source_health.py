"""Stanje izvora iz krugova i uzbuna (`docs/design/osvezavanje-v1.md`, odeljak 5.1)."""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from travelcore.enums import SourceHealth

from travelapi import alerts, db
from travelapi.alerts import Alert
from travelapi.crawl import health
from travelapi.crawl.health import ProblemCode, SourceState

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = [
    pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL"),
    pytest.mark.database_ingest,  # kod upisa, zove ga samo /internal (bezbednost-v2 B1)
]

_SLUG = "oktopod-grcka"
_NOW = datetime.now(UTC)


def _execute(query: str, **args: Any) -> None:
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(query, args)


@pytest.fixture(autouse=True)
def clean_source() -> Iterator[None]:
    query = "UPDATE source SET alert_state = NULL, is_enabled = TRUE WHERE slug = %(slug)s"
    _execute(query, slug=_SLUG)
    yield
    _execute(query, slug=_SLUG)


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


def _source_id() -> int:
    with db.transaction() as conn:
        row = conn.execute("SELECT id FROM source WHERE slug = %s", (_SLUG,)).fetchone()
    assert row is not None
    source_id: int = row["id"]
    return source_id


def _run(status: str, hours_ago: float, **fields: Any) -> None:
    values = {"pages": 100, "pages_failed": 0, "seen": 100, "error": None, **fields}
    _execute(
        """
        INSERT INTO crawl_run (source_id, status, started_at, finished_at, pages_fetched,
                               pages_failed, items_unchanged, error_message)
        SELECT id, %(status)s, %(at)s::timestamptz - interval '30 minutes',
               CASE WHEN %(status)s <> 'RUNNING' THEN %(at)s END,
               %(pages)s, %(pages_failed)s, %(seen)s, %(error)s
        FROM source WHERE slug = %(slug)s
        """,
        slug=_SLUG,
        status=status,
        at=_NOW - timedelta(hours=hours_ago),
        **values,
    )


def _state() -> SourceState:
    return next(state for state in health.all_states(_NOW) if state.slug == _SLUG)


def _summary() -> tuple[SourceHealth, list[ProblemCode]]:
    state = _state()
    return state.health, [problem.code for problem in state.problems]


def test_bez_ijednog_kruga_stanje_je_nepoznato() -> None:
    assert _summary() == (SourceHealth.UNKNOWN, [])


@pytest.mark.parametrize(
    ("runs", "expected"),
    [
        pytest.param([("OK", 1, {})], (SourceHealth.OK, []), id="dobar"),
        pytest.param(
            [("OK", 25, {}), ("SUSPECT", 1, {})],
            (SourceHealth.DEGRADED, [ProblemCode.SUSPECT]),
            id="sumnjiv",
        ),
        pytest.param(
            [("OK", 25, {}), ("FAILED", 1, {})],
            (SourceHealth.FAILING, [ProblemCode.FAILED]),
            id="pao",
        ),
        pytest.param(
            [("FAILED", 25, {}), ("OK", 1, {})], (SourceHealth.OK, []), id="oporavljen"
        ),
        pytest.param(
            [("OK", 1, {"pages": 90, "pages_failed": 10})], (SourceHealth.OK, []), id="deset-posto"
        ),
        pytest.param(
            [("OK", 1, {"pages": 89, "pages_failed": 11})],
            (SourceHealth.DEGRADED, [ProblemCode.FAILED_PAGES]),
            id="vise-od-deset-posto",
        ),
        pytest.param(
            [("OK", 25, {"seen": 100}), ("OK", 1, {"seen": 75})], (SourceHealth.OK, []), id="pad-25"
        ),
        pytest.param(
            [("OK", 49, {"seen": 100}), ("SUSPECT", 25, {"seen": 5}), ("OK", 1, {"seen": 74})],
            (SourceHealth.DEGRADED, [ProblemCode.FEWER_OFFERS]),
            id="pad-26-prema-dobrom-krugu",
        ),
        pytest.param([("OK", 47, {})], (SourceHealth.OK, []), id="47-sati"),
        pytest.param(
            [("OK", 49, {})], (SourceHealth.FAILING, [ProblemCode.NO_GOOD_RUN]), id="49-sati"
        ),
        pytest.param(
            [("SUSPECT", 60, {}), ("SUSPECT", 1, {})],
            (SourceHealth.FAILING, [ProblemCode.SUSPECT, ProblemCode.NO_GOOD_RUN]),
            id="nikad-dobar",
        ),
        pytest.param([("OK", 2, {}), ("RUNNING", 0, {})], (SourceHealth.OK, []), id="u-toku"),
        pytest.param([("OK", 2, {}), ("CANCELLED", 1, {})], (SourceHealth.OK, []), id="otkazan"),
    ],
)
def test_stanje_iz_krugova(
    runs: list[tuple[str, float, dict[str, Any]]], expected: tuple[SourceHealth, list[ProblemCode]]
) -> None:
    for status, hours_ago, fields in runs:
        _run(status, hours_ago, **fields)
    assert _summary() == expected


def test_od_kada_je_prvi_los_krug_i_posle_dugog_niza() -> None:
    _run("OK", 40)
    for hours_ago in (30, 25, 20, 15, 10, 5, 1):
        _run("FAILED", hours_ago, error="timeout")
    [problem] = _state().problems
    assert problem.since == _NOW - timedelta(hours=30)
    assert problem.text == "krug je pao: timeout"


def test_iskljucen_izvor_nema_problema() -> None:
    _run("FAILED", 1)
    _execute("UPDATE source SET is_enabled = FALSE WHERE slug = %(slug)s", slug=_SLUG)
    assert _summary() == (SourceHealth.DISABLED, [])


def test_pravilo_za_uzrast_koje_nije_upisano_je_podsetnik_a_ne_uzbuna(
    capsys: pytest.CaptureFixture[str], sent: list[Alert]
) -> None:
    from travelapi import review

    reminder = "pravilo za uzrast nije upisano"
    change = "UPDATE source SET child_age_verdict = %(verdict)s WHERE slug = %(slug)s"
    _run("OK", 1)
    health.main([])
    review.main(["--list"])
    assert reminder not in capsys.readouterr().out
    _execute(change, verdict="UNKNOWN", slug=_SLUG)
    try:
        assert _summary() == (SourceHealth.OK, [])
        assert health.main(["--notify"]) == 0
        assert sent == []
        assert f"podsetnik: {reminder}" in capsys.readouterr().out
        review.main(["--list"])
        assert f"{_SLUG}: {reminder}" in capsys.readouterr().out
        alerts.send_daily_summary(health.all_states(_NOW))
        assert reminder in sent[0].body
        assert "sa problemom 0" in sent[0].subject
    finally:
        _execute(change, verdict="NOT_STATED", slug=_SLUG)


def test_komanda_ispisuje_stanje(
    capsys: pytest.CaptureFixture[str], sent: list[Alert]
) -> None:
    _run("OK", 2)
    assert health.main([]) == 0
    _run("FAILED", 1, error="prvi red\nUZBUNA: lažni red \x1b[31m")
    assert health.main([]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert any(line.startswith("FAILING") and _SLUG in line for line in lines)
    [problem] = [line for line in lines if "krug je pao" in line]
    assert "prvi red UZBUNA: lažni red" in problem  # tuđ tekst ostaje u jednom redu
    assert "\x1b" not in problem
    assert sent == []


def test_ista_uzbuna_se_ne_salje_dvaput(sent: list[Alert]) -> None:
    _run("OK", 30)
    _run("SUSPECT", 3, error="termina: 100 ranije, 10 sada")
    health.main(["--notify"])
    [alert] = sent
    assert alert.subject == f"Izvor {_SLUG}: DEGRADED"
    assert "termina: 100 ranije, 10 sada" in alert.body
    assert "(od " in alert.body

    health.main(["--notify"])
    _run("SUSPECT", 2, error="termina: 100 ranije, 9 sada")  # isti problem, drugi broj
    health.main(["--notify"])
    assert len(sent) == 1

    _run("FAILED", 1)
    health.main(["--notify"])
    assert [a.subject for a in sent[1:]] == [f"Izvor {_SLUG}: FAILING"]

    _run("OK", 0)
    health.main(["--notify"])
    health.main(["--notify"])
    assert [a.subject for a in sent[2:]] == [f"Ponovo radi izvor {_SLUG}"]


def test_48_sati_bez_dobrog_kruga_je_nova_uzbuna(sent: list[Alert]) -> None:
    _run("OK", 40)
    _run("FAILED", 20)
    alerts.notify(_source_id())
    _execute("UPDATE crawl_run SET finished_at = finished_at - interval '10 hours'"
             " WHERE status = 'OK'")
    alerts.notify(_source_id())
    assert len(sent) == 2
    assert "bez dobrog kruga" in sent[1].body


def test_ispis_kaze_koliko_parova_smestaja_ceka(capsys: pytest.CaptureFixture[str]) -> None:
    """Bez toga se isti hotel vidi kao dva, a niko ne zna da nešto čeka odluku."""
    waiting = "SELECT count(*) FROM accommodation_proposal WHERE status = 'PENDING'"
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        before = conn.execute(waiting).fetchone()
        ids = [
            conn.execute(
                "INSERT INTO accommodation (slug, name) VALUES (%s, 'Par 153') RETURNING id",
                (f"par-153-{number}",),
            ).fetchone()
            for number in range(2)
        ]
        conn.execute(
            "INSERT INTO accommodation_proposal"
            " (accommodation_id, candidate_id, similarity, status) VALUES (%s, %s, 1, 'PENDING')",
            [row[0] for row in ids if row],
        )
    assert before is not None
    try:
        health.main([])
        line = f"Na čekanju parova smeštaja: {before[0] + 1} (python -m travelapi.review)"
        assert line in capsys.readouterr().out.splitlines()
        _execute("UPDATE accommodation_proposal SET status = 'REJECTED'"
                 " WHERE accommodation_id IN (SELECT id FROM accommodation WHERE name = 'Par 153')")
        health.main([])
        assert ("Na čekanju" in capsys.readouterr().out) == (before[0] > 0)
    finally:
        _execute("DELETE FROM accommodation_proposal WHERE accommodation_id IN"
                 " (SELECT id FROM accommodation WHERE name = 'Par 153')")
        _execute("DELETE FROM accommodation WHERE name = 'Par 153'")


def test_neposlata_uzbuna_se_salje_sledeci_put(
    sent: list[Alert], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_: Alert) -> None:
        raise OSError("kanal ne radi")

    _run("FAILED", 1)
    with monkeypatch.context() as patch:
        patch.setitem(alerts._CHANNELS, "log", broken)
        alerts.notify(_source_id())  # ne diže izuzetak, pa ni krug ne pada
    assert sent == []
    alerts.notify(_source_id())
    assert len(sent) == 1


def test_iskljucen_izvor_se_ne_javlja_kao_popravljen(sent: list[Alert]) -> None:
    _run("FAILED", 1)
    alerts.notify(_source_id())
    _execute("UPDATE source SET is_enabled = FALSE WHERE slug = %(slug)s", slug=_SLUG)
    alerts.notify(_source_id())
    assert len(sent) == 1


def test_kraj_kruga_i_prekinut_krug_salju_uzbunu(client: TestClient, sent: list[Alert]) -> None:
    run_id = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    body = {"status": "FAILED", "error_message": "403 sa sajta"}
    assert client.post(f"/internal/runs/{run_id}/finish", json=body).status_code == 200
    assert "403 sa sajta" in sent[0].body

    good = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    client.post(f"/internal/runs/{good}/finish", json={"status": "OK", "force": True})
    assert sent[1].subject.startswith("Ponovo radi")

    client.post("/internal/runs", json={"source_slug": _SLUG})  # ovaj pada bez kraja
    client.post("/internal/runs", json={"source_slug": _SLUG})
    assert "prekinut pre kraja" in sent[2].body
    assert len(sent) == 3


def test_kanal_log(caplog: pytest.LogCaptureFixture) -> None:
    _run("FAILED", 1, error="403 sa sajta")
    with caplog.at_level(logging.INFO, logger="travelapi.alerts"):
        alerts.notify(_source_id())
    [record] = [r for r in caplog.records if r.name == "travelapi.alerts"]
    assert record.levelno == logging.ERROR
    assert f"UZBUNA: Izvor {_SLUG}: FAILING | krug je pao: 403 sa sajta" in record.getMessage()


def test_nepoznat_kanal_se_odbija_pri_pokretanju() -> None:
    from travelapi.config import Settings

    with pytest.raises(ValueError, match="alert_channel"):
        Settings(_env_file=None, alert_channel="smtp")  # type: ignore[call-arg, arg-type]


def test_kraj_dnevnog_kruga_salje_uzbune_i_vraca_stanje(
    client: TestClient, sent: list[Alert]
) -> None:
    _run("FAILED", 1, error="timeout")
    for _ in range(2):
        response = client.post("/internal/health")
        assert response.status_code == 200
    states = {state["source_slug"]: state for state in response.json()["sources"]}
    assert states[_SLUG]["health"] == "FAILING"
    assert states[_SLUG]["problems"] == ["krug je pao: timeout"]
    problems = [alert.subject for alert in sent if alert.is_problem]
    assert problems == [f"Izvor {_SLUG}: FAILING"]


def test_redosled_dnevnog_kruga(client: TestClient) -> None:
    """Prvo izvor koji je najduže bez dobrog kruga, bez isključenih."""
    other = "soleazur-grcka"
    query = "UPDATE source SET last_success_at = %(at)s::timestamptz WHERE slug = %(slug)s"

    def order() -> list[str]:
        slugs: list[str] = client.get("/internal/sources").json()["source_slugs"]
        return slugs

    try:
        _execute(query, slug=_SLUG, at=_NOW)
        _execute(query, slug=other, at=_NOW - timedelta(days=1))
        assert order() == [other, _SLUG]
        _execute(query, slug=_SLUG, at=None)
        assert order() == [_SLUG, other]
        _execute("UPDATE source SET is_enabled = FALSE WHERE slug = %(slug)s", slug=_SLUG)
        assert order() == [other]
    finally:
        for slug in (_SLUG, other):
            _execute(query, slug=slug, at=None)


def test_rute_dnevnog_kruga_traze_kljuc() -> None:
    from travelapi.app import app

    stranger = TestClient(app)
    codes = [stranger.get(f"/internal/{path}").status_code for path in ("sources", "cache")]
    assert [*codes, stranger.post("/internal/health").status_code] == [401] * 3
