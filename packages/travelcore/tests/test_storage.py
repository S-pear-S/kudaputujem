"""Koren za podatke (`travelcore.storage`, docs/PODACI.md, ZADATAK 160)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from travelcore import storage
from travelcore.storage import DataFolder, data_dir, data_path

if sys.platform == "win32":
    import _winapi

_ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "podaci"))
    return (tmp_path / "podaci").resolve()


def test_putanja_je_u_svom_folderu(root: Path) -> None:
    path = data_path(DataFolder.PAGES, "soleazur", "2026-12-24", "cenovnik-2.html")
    assert path == root / "strane" / "soleazur" / "2026-12-24" / "cenovnik-2.html"
    assert data_path(DataFolder.IMAGES_READY) == root / "slike" / "spremne"


@pytest.mark.parametrize(
    "name",
    [
        "..",
        ".",
        "",
        "../kopije",
        "..\\kopije",
        "a/../../b",
        "/etc/passwd",
        "C:\\Windows",
        "C:",
        "strana.html:skriveno",
        "\\\\server\\deljeno",
        "a\0b",
        "a\n",
        ".env",
    ],
)
def test_putanja_ne_izlazi_iz_korena(root: Path, name: str) -> None:
    for names in ((name,), ("soleazur", name), (name, "strana.html")):
        with pytest.raises(ValueError, match="nedozvoljeno ime"):
            data_path(DataFolder.PAGES, *names)


def test_link_ka_drugom_folderu_ne_izvodi_iz_korena(root: Path, tmp_path: Path) -> None:
    outside = tmp_path / "van"
    outside.mkdir()
    (root / "strane").mkdir(parents=True)
    link = root / "strane" / "izvor"
    if sys.platform == "win32":
        _winapi.CreateJunction(str(outside), str(link))  # simbolički link traži posebno pravo
    else:
        link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="izlazi iz foldera"):
        data_path(DataFolder.PAGES, "izvor", "strana.html")


def test_koren_bez_podesavanja(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("DATA_DIR", raising=False)
    assert data_dir() == _ROOT / "podaci"
    monkeypatch.setattr(storage, "_REPO", tmp_path)  # instaliran paket, bez repoa
    assert data_dir() == storage.SERVER_DATA_DIR


def test_relativan_koren_se_odbija(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATA_DIR", "podaci")
    with pytest.raises(ValueError, match="puna putanja"):
        data_dir()


@pytest.mark.parametrize("folder", list(DataFolder))
def test_podaci_nisu_u_gitu(folder: DataFolder) -> None:
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", f"podaci/{folder.value}/fajl.html"], cwd=_ROOT, check=False
    )
    assert ignored.returncode == 0


def test_podaci_ne_idu_u_sliku() -> None:
    rules = (_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    rules = [line for line in rules if line and not line.startswith("#")]
    assert rules[0] == "*"
    assert not [line for line in rules if line.startswith("!") and "podaci" in line]
