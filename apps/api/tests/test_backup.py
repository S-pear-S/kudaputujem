"""Kopija baze i vraćanje (`scripts/backup.py`), nad test bazom i pravim probnim kontejnerom."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(
    DATABASE_URL is None or not DATABASE_URL.endswith(":5433/kudaputujem_test"),
    reason="radi samo nad postgres-test",
)

_CONTAINER = "kudaputujem-postgres-test"
_NOW = datetime(2026, 12, 20, 3, 15, tzinfo=UTC)

_spec = importlib.util.spec_from_file_location(
    "backup", Path(__file__).resolve().parents[3] / "scripts" / "backup.py"
)
assert _spec is not None and _spec.loader is not None
backup: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(backup)


def _write_run() -> None:
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        conn.execute(
            "INSERT INTO crawl_run (source_id, status) SELECT id, 'OK' FROM source LIMIT 1"
        )


def _manifest(dump: Path) -> dict[str, Any]:
    content: dict[str, Any] = json.loads(dump.with_suffix(".json").read_text(encoding="utf-8"))
    return content


def _old_copy(folder: Path, days: int, rows: dict[str, int], name: str = "kudaputujem_test") -> str:
    path = folder / f"{name}-{_NOW - timedelta(days=days):%Y-%m-%d-%H%M%S}.dump"
    path.write_bytes(b"stara kopija")
    path.with_suffix(".json").write_text(json.dumps({"rows": rows}), encoding="utf-8")
    return path.name


def _dumps(folder: Path) -> set[str]:
    return {path.name for path in folder.glob("*.dump")}


def _probe_containers() -> str:
    command = ["docker", "ps", "-aq", "--filter", "name=kudaputujem-restore-"]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout


def test_kopija_se_vraca_i_kad_se_tokom_nje_upisuje(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_run()
    run = backup._run

    def writing_meanwhile(command: list[str], what: str, **options: Any) -> str:
        if what.startswith("pg_dump"):
            _write_run()
        result: str = run(command, what, **options)
        return result

    monkeypatch.setattr(backup, "_run", writing_meanwhile)
    path = backup.dump(_CONTAINER, tmp_path, 14, _NOW)
    assert path.name == "kudaputujem_test-2026-12-20-031500.dump"
    assert _manifest(path)["rows"]["public.crawl_run"] == 1

    assert backup.main(["check", str(path)]) == 0
    assert "isto kao baza" in capsys.readouterr().out

    manifest = _manifest(path)
    manifest["rows"]["public.source"] += 1
    path.with_suffix(".json").write_text(json.dumps(manifest), encoding="utf-8")
    assert backup.main(["check", str(path)]) == 1
    assert "public.source: 3 u bazi, 2 u kopiji" in capsys.readouterr().err
    assert _probe_containers() == ""


def test_ostecena_kopija_se_odbija(tmp_path: Path) -> None:
    path = backup.dump(_CONTAINER, tmp_path, 14, _NOW)
    path.write_bytes(path.read_bytes()[:-5000])
    with pytest.raises(backup.BackupError, match="hes se ne slaze"):
        backup.check(path)

    manifest = {**_manifest(path), "sha256": backup._sha256(path)}
    path.with_suffix(".json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(backup.BackupError, match="vracanje nije uspelo"):
        backup.check(path)
    assert _probe_containers() == ""


@pytest.mark.parametrize(
    ("what", "script", "message"),
    [
        ("_DUMP", "echo pola; echo nema mesta >&2; exit 1", "nema mesta"),
        ("_DUMP", "exit 0", "ne moze da se procita"),
        ("_ROWS", "SELECT E'public.offer\\t0';", "nema nijedan red"),
    ],
    ids=["pg-dump-pao", "prazan-fajl", "prazna-baza"],
)
def test_losa_kopija_se_ne_cuva_i_ne_brise_stare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, what: str, script: str, message: str
) -> None:
    old = _old_copy(tmp_path, 30, {})
    monkeypatch.setattr(backup, what, script)
    with pytest.raises(backup.BackupError, match=message):
        backup.dump(_CONTAINER, tmp_path, 14, _NOW)
    assert {path.name for path in tmp_path.iterdir()} == {old, old.replace(".dump", ".json")}


def test_cuva_se_zadat_broj_dana(tmp_path: Path) -> None:
    _old_copy(tmp_path, 15, {})
    kept = _old_copy(tmp_path, 14, {"public.source": 2})
    other = _old_copy(tmp_path, 99, {}, name="druga_baza")
    (tmp_path / "kudaputujem_test-rucna.dump").write_bytes(b"x")
    new = backup.dump(_CONTAINER, tmp_path, 14, _NOW)
    assert _dumps(tmp_path) == {kept, other, "kudaputujem_test-rucna.dump", new.name}
    assert len(list(tmp_path.glob("*.json"))) == 3


def test_tabela_koja_je_ostala_prazna_cuva_stare_kopije(tmp_path: Path) -> None:
    old = _old_copy(tmp_path, 30, {"public.price_history": 5000, "public.source": 2})
    with pytest.raises(backup.BackupError, match=r"bez redova: public\.price_history\."):
        backup.dump(_CONTAINER, tmp_path, 14, _NOW)
    assert _dumps(tmp_path) == {old, "kudaputujem_test-2026-12-20-031500.dump"}


def test_nula_dana_se_odbija(tmp_path: Path) -> None:
    with pytest.raises(backup.BackupError, match="bar 1"):
        backup.dump(_CONTAINER, tmp_path, 0, _NOW)
