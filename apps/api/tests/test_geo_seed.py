"""geo.yaml i migracije govore isto, a primenjena migracija se ne prepisuje."""

from __future__ import annotations

import importlib.util
import os
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "gen_geo_seed.py"
_spec = importlib.util.spec_from_file_location("gen_geo_seed", _SCRIPT)
assert _spec is not None and _spec.loader is not None
geo = importlib.util.module_from_spec(_spec)
sys.modules["gen_geo_seed"] = geo  # `dataclass` traži modul po imenu
_spec.loader.exec_module(geo)

_SEED = geo.SEED.read_text(encoding="utf-8")


@pytest.fixture
def conn() -> Iterator[psycopg.Connection[Any]]:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        pytest.skip("DATABASE_URL nije postavljen")
    with psycopg.connect(database_url) as connection:
        yield connection
        connection.rollback()


def test_geo_yaml_i_baza_su_uskladjeni(conn: psycopg.Connection[Any]) -> None:
    difference = geo.compare(geo.read_seed(_SEED), conn)
    assert difference.report == []
    assert difference.conflicts == []


def test_razlika_dodaje_samo_novo_mesto(conn: psycopg.Connection[Any]) -> None:
    seed = geo.read_seed(
        _SEED + "\nXX:\n  name_sr: Proba\n  children:\n"
        "    - { name_sr: Đuro'va, kind: CITY, aliases: [djurovo] }\n"
    )
    difference = geo.compare(seed, conn)
    assert difference.report == [
        "novo mesto: proba",
        "novo mesto: djuro-va",
        "novo ime: Proba -> proba",
        "novo ime: Đuro'va -> djuro-va",
        "novo ime: djurovo -> djuro-va",
    ]
    conn.execute("\n".join(difference.statements).encode())
    after = geo.compare(seed, conn)
    assert (after.report, after.conflicts) == ([], [])


def test_izmenjeno_mesto_i_ime_drugog_mesta(conn: psycopg.Connection[Any]) -> None:
    conn.execute("UPDATE destination SET is_ski = TRUE, popularity = 1 WHERE slug = 'lassi'")
    conn.execute(
        "UPDATE destination_alias SET destination_id = (SELECT id FROM destination"
        " WHERE slug = 'grcka') WHERE normalized = 'lassi' AND source_id IS NULL"
    )
    difference = geo.compare(geo.read_seed(_SEED), conn)
    assert difference.report == ["izmenjeno mesto: lassi"]
    assert difference.conflicts == ["ime Lassi: geo.yaml lassi, baza grcka (CONFIRMED)"]

    conn.execute("\n".join(difference.statements).encode())
    row = conn.execute("SELECT is_ski, popularity FROM destination WHERE slug = 'lassi'").fetchone()
    assert row == (False, 1)  # popularnost doterana u bazi ostaje


@pytest.mark.parametrize(
    "name", ["V2__seed_geo.sql", "V2__drugo.sql", "V1__x.sql", "../V9__x.sql", "seed.sql"]
)
def test_postojeca_migracija_se_ne_dira(tmp_path: Path, name: str) -> None:
    applied = tmp_path / "V2__seed_geo.sql"
    applied.write_text("primenjeno", encoding="utf-8")
    with pytest.raises(ValueError):
        geo.write_migration(name, ["SELECT 1;"], tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == [applied.name]
    assert applied.read_text(encoding="utf-8") == "primenjeno"


def test_nova_migracija_se_pise(tmp_path: Path) -> None:
    (tmp_path / "V2__seed_geo.sql").touch()
    path = geo.write_migration("V3__nova_mesta.sql", ["SELECT 1;"], tmp_path)
    assert path.read_text(encoding="utf-8").endswith("\nSELECT 1;\n")
