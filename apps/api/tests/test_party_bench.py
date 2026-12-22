"""`scripts/party_bench.py`: racunanje p95, poredjenje sa granicama i odbijanje druge baze.
Samo merenje radi rucno nad postgres-load (docs/design/brzina-v1.md)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "party_bench.py"


def _bench() -> ModuleType:
    spec = importlib.util.spec_from_file_location("party_bench", _SCRIPT)
    if spec is None or spec.loader is None:
        pytest.fail(f"nema skripte {_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_p95_po_najblizem_rangu() -> None:
    bench = _bench()
    assert bench.p95([float(n) for n in range(1, 21)]) == 19.0
    assert bench.p95([float(n) for n in range(1, 101)]) == 95.0
    assert bench.p95([7.0]) == 7.0
    # 95 % od 7 je 6,65: rang se zaokruzuje navise, pa je to najveca vrednost.
    assert bench.p95([float(n) for n in range(1, 8)]) == 7.0


def test_granice_prijavljuju_prekoracenje_stavku_bez_granice_i_visak() -> None:
    bench = _bench()
    assert bench.over_limits({"a": 100.0}, {"a": 100.0}) == []
    assert bench.over_limits({"a": 101.0, "b": 1.0}, {"a": 100.0, "c": 5.0}) == [
        "a: p95 101 ms, granica 100 ms",
        "b: nema granice u party_bench_limits.json",
        "c: granica za stavku koja se ne meri",
    ]


def test_svaka_stavka_ima_granicu() -> None:
    bench = _bench()
    limits = json.loads(bench.LIMITS.read_text(encoding="utf-8"))
    assert set(limits) == set(bench._targets([1]))


def test_odbija_bazu_koja_nije_postgres_load(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://kudaputujem_test:kudaputujem_test@localhost:5433/kudaputujem_test",
    )
    assert _bench().main([]) == 1
    assert "Odbijeno" in capsys.readouterr().err
