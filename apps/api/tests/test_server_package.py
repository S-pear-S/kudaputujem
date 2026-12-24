"""Paket za server (`compose.server.yml`, `docker/server/`, `.dockerignore`, docs/SERVER.md).

Bez Dockera: proverava ono što jedna neoprezna izmena tiho pokvari. Da paket stvarno radi,
proverava se probom.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

_ROOT = Path(__file__).resolve().parents[3]
_SERVER = _ROOT / "docker" / "server"
_DOCKERFILES = sorted(_SERVER.glob("*.Dockerfile"))
_SERVICES: dict[str, dict[str, Any]] = yaml.safe_load(
    (_ROOT / "compose.server.yml").read_text(encoding="utf-8")
)["services"]
_DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")


def test_baza_nije_izlozena_i_nema_izlaz() -> None:
    compose = yaml.safe_load((_ROOT / "compose.server.yml").read_text(encoding="utf-8"))
    assert "ports" not in _SERVICES["db"]
    assert _SERVICES["db"]["networks"] == ["data"]
    assert compose["networks"]["data"] == {"internal": True}
    assert "data" not in _SERVICES["web"]["networks"]


def test_portovi_su_samo_na_ovom_racunaru() -> None:
    published = {name: s["ports"] for name, s in _SERVICES.items() if "ports" in s}
    assert set(published) == {"api", "web"}
    assert all(port.startswith("127.0.0.1:") for ports in published.values() for port in ports)


def test_skreper_i_migracije_ne_krecu_sami() -> None:
    manual = {name for name, service in _SERVICES.items() if service.get("profiles")}
    assert manual == {"owner", "scraper"}
    assert _SERVICES["scraper"]["restart"] == "no"
    assert "restart" not in _SERVICES["owner"]


@pytest.mark.parametrize("name", sorted(_SERVICES))
def test_usluga_nema_privilegije(name: str) -> None:
    service = _SERVICES[name]
    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert service["security_opt"] == ["no-new-privileges:true"]


def test_svaka_tajna_je_obavezna_i_ide_samo_kome_treba() -> None:
    owners: dict[str, set[str]] = {}
    for name, service in _SERVICES.items():
        for value in service["environment"].values():
            for variable, rest in re.findall(r"\$\{(\w+)([^}]*)\}", str(value)):
                if re.search("PASSWORD|KEY", variable):
                    assert rest == ":?", f"{variable} u {name} nije obavezna"
                    owners.setdefault(variable, set()).add(name)
    assert owners == {
        "DB_OWNER_PASSWORD": {"db", "owner"},
        "DB_API_PASSWORD": {"api"},
        "DB_INGEST_PASSWORD": {"api"},
        "INGEST_API_KEY": {"api", "scraper"},
        "ADMIN_API_KEY": {"api"},
    }


def test_nase_slike_se_ne_skidaju_a_tudje_su_zakljucane() -> None:
    for name, service in _SERVICES.items():
        ours = service["image"].startswith("kudaputujem-")
        assert (service.get("pull_policy") == "never") is ours, name
        assert ours or _DIGEST.search(service["image"]), name
    for path in _DOCKERFILES:
        bases = re.findall(r"^FROM (\S+)", path.read_text(encoding="utf-8"), re.MULTILINE)
        assert bases, path.name
        assert all(_DIGEST.search(base) for base in bases), path.name


@pytest.mark.parametrize("path", _DOCKERFILES, ids=lambda path: path.name)
def test_proces_u_slici_nije_root(path: Path) -> None:
    final = path.read_text(encoding="utf-8").rpartition("\nFROM ")[2]
    assert re.findall(r"^USER (.+)$", final, re.MULTILINE) == ["10001:10001"]


def test_u_sliku_ide_samo_dozvoljeno() -> None:
    lines = (_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    rules = [line for line in lines if line and not line.startswith("#")]
    allowed = [rule for rule in rules if rule.startswith("!")]
    assert rules[0] == "*"
    assert allowed == [
        "!docker/server/api.lock",
        "!docker/server/scraper.lock",
        "!docker/server/require-env.sh",
        "!packages/travelcore/src",
        "!apps/api/alembic.ini",
        "!apps/api/migrations",
        "!apps/api/src",
        "!apps/scrapers/src",
        "!apps/web",
    ]
    # Važi poslednje pravilo koje odgovara, pa zabrane moraju da budu iza svih dozvola.
    after = rules[rules.index(allowed[-1]) + 1 :]
    assert {"**/.env*", "**/*.html", "**/tests", "**/node_modules"} <= set(after)


def _locked(path: Path) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    package = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if match := re.match(r"([\w.-]+==\S+)", line):
            package = match.group(1)
            found[package] = set()
        elif match := re.search(r"--hash=(sha256:\w+)", line):
            found[package].add(match.group(1))
    return found


@pytest.mark.parametrize("name", ["api", "scraper"])
def test_paketi_u_slici_su_oni_iz_testova(name: str) -> None:
    tested = _locked(_ROOT / "requirements.lock")
    image = _locked(_SERVER / f"{name}.lock")
    assert len(image) > 20
    for package, hashes in image.items():
        assert package in tested, f"{package}: pokrenuti docker/server/make-locks.sh"
        assert hashes
        assert hashes <= tested[package], package
    assert not [p for p in image if re.match("pytest|ruff|mypy|respx|coverage", p)]


_SH = shutil.which("sh")


def _start(**env: str) -> subprocess.CompletedProcess[str]:
    assert _SH is not None
    return subprocess.run(
        [_SH, str(_SERVER / "require-env.sh"), "echo", "krenulo"],
        env={"PATH": os.environ["PATH"], "REQUIRED_ENV": "KLJUC", "DECLARED_ENV": "SAJT", **env},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.skipif(_SH is None, reason="nema sh")
def test_bez_obavezne_vrednosti_proces_ne_krece() -> None:
    assert _start(KLJUC="tajna", SAJT="").stdout == "krenulo\n"
    for env, missing in (
        ({"SAJT": ""}, "KLJUC"),
        ({"KLJUC": "", "SAJT": ""}, "KLJUC"),
        ({"KLJUC": "tajna"}, "SAJT"),
    ):
        result = _start(**env)
        assert (result.returncode, result.stdout) == (1, "")
        assert missing in result.stderr
        assert "tajna" not in result.stderr


@pytest.mark.skipif(_SH is None, reason="nema sh")
@pytest.mark.parametrize("trusted", ["*", "10.0.0.1,*", "0.0.0.0/0", "10.0.0.1,::/0"])
def test_api_ne_veruje_svima(trusted: str) -> None:
    result = _start(KLJUC="k", SAJT="", FORWARDED_ALLOW_IPS=trusted)
    assert result.returncode == 1
    assert "FORWARDED_ALLOW_IPS" in result.stderr
    assert _start(KLJUC="k", SAJT="", FORWARDED_ALLOW_IPS="10.0.0.0/24,1.2.3.4").returncode == 0
