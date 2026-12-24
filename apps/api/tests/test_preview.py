"""Lokalni pregled: `scripts/preview_seed.py`, `PREVIEW_TODAY` i primeri iz docs/PREGLED.md."""

from __future__ import annotations

import os
import re
import runpy
import subprocess
import sys
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

DATABASE_URL = os.environ.get("DATABASE_URL")
needs_db = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = _ROOT / "apps" / "api" / "scripts" / "preview_seed.py"
_LOAD_SCRIPT = _SCRIPT.with_name("load_seed.py")
_GUIDE = _ROOT / "docs" / "PREGLED.md"
_LAUNCHER = _ROOT / "scripts" / "pregled.ps1"

# Nalog ne postoji ni u jednoj bazi: ni pokvarena provera ne bi stigla do razvojnih podataka.
_WRONG_DATABASES = [
    pytest.param("postgresql://niko:niko@localhost:5432/kudaputujem", id="razvojna"),
    pytest.param("postgresql://niko:niko@localhost:5433/kudaputujem_test", id="test"),
    pytest.param("postgresql://niko:niko@localhost:5432/kudaputujem_preview", id="port-razvojne"),
    pytest.param("postgresql://niko:niko@localhost:5433/kudaputujem_preview", id="port-test"),
    pytest.param("postgresql://niko:niko@localhost/kudaputujem_preview", id="bez-porta"),
    pytest.param("postgresql://niko:niko@localhost:5435/kudaputujem", id="drugo-ime-baze"),
    pytest.param(
        "postgresql://niko:niko@db.primer.rs:5435/kudaputujem_preview", id="drugi-racunar"
    ),
    pytest.param(
        "postgresql://niko:niko@localhost:5435,localhost:5432/kudaputujem_preview",
        id="dve-adrese",
    ),
    pytest.param(
        "postgresql://niko:niko@localhost:5435/kudaputujem_preview?hostaddr=10.0.0.1",
        id="hostaddr",
    ),
]


def _run_script(
    database_url: str | None, script: Path = _SCRIPT, *args: str
) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    if database_url is not None:
        env["DATABASE_URL"] = database_url
    return subprocess.run(
        [sys.executable, str(script), *args],
        env={**env, "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


@pytest.mark.parametrize("database_url", [*_WRONG_DATABASES, pytest.param(None, id="nema-url")])
def test_script_refuses_other_databases(database_url: str | None) -> None:
    result = _run_script(database_url)
    assert result.returncode == 1
    assert "Odbijeno" in result.stderr
    assert "Traceback" not in result.stderr
    assert "niko" not in result.stderr  # poruka ne nosi konekcioni string


@pytest.mark.parametrize("database_url", _WRONG_DATABASES)
def test_preview_today_is_rejected_outside_preview_database(database_url: str) -> None:
    from travelapi.config import Settings

    with pytest.raises(ValidationError, match="PREVIEW_TODAY") as exc:
        Settings(database_url=database_url, preview_today=date(2026, 8, 16))
    assert "niko" not in str(exc.value)  # poruka ide u log


def test_guide_uses_preview_database() -> None:
    """Adresa iz uputstva prolazi proveru, a vodi na servis iz docker-compose.yml."""
    from travelapi.config import Settings

    match = re.search(r'\$env:DATABASE_URL = "(\S+)"', _GUIDE.read_text(encoding="utf-8"))
    assert match is not None
    url = urlsplit(match.group(1))
    assert Settings(database_url=match.group(1), preview_today=_guide_today()).preview_today

    compose = (_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    service = compose.split("\n  postgres-preview:\n")[1]
    assert f'"127.0.0.1:{url.port}:5432"' in service
    assert f"POSTGRES_DB: {url.path.lstrip('/')}\n" in service
    assert f"POSTGRES_USER: {url.username}\n" in service
    assert f"POSTGRES_PASSWORD: {url.password}\n" in service


def test_script_starts_what_the_guide_describes() -> None:
    """`pregled.ps1` radi isto što i ručni koraci, i ne zna za razvojnu i test bazu."""
    script = _LAUNCHER.read_text(encoding="utf-8")
    guide = _GUIDE.read_text(encoding="utf-8")
    addresses = set(re.findall(r"postgresql://[^\s\"]+", guide))
    assert len(addresses) == 3
    assert set(re.findall(r"postgresql://[^\s\"]+", script)) == addresses
    assert f'$env:PREVIEW_TODAY = "{_guide_today()}"' in script
    code = "\n".join(line for line in script.splitlines() if not line.startswith("#"))
    assert not re.search(r"5432|5433|compose down|volume", code)
    # Windows PowerShell čita fajl bez BOM-a kao ANSI, pa bi naša slova bila pokvarena.
    assert script.isascii()


@pytest.mark.parametrize(
    "database_url",
    [
        "postgresql://niko:niko@localhost:5432/kudaputujem",
        "postgresql://niko:niko@localhost:5433/kudaputujem_test",
        "postgresql://niko:niko@localhost:5435/kudaputujem_preview",
        "postgresql://niko:niko@localhost:5432/kudaputujem_load",
        None,
    ],
)
def test_load_script_refuses_other_databases(database_url: str | None) -> None:
    """Skripta za merenje brzine prvo briše sve ponude, pa pogrešna baza znači gubitak podataka."""
    result = _run_script(database_url, _LOAD_SCRIPT, "1")
    assert result.returncode == 1
    assert "Odbijeno" in result.stderr


def test_preview_today_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    from travelapi.config import Settings

    monkeypatch.delenv("PREVIEW_TODAY", raising=False)
    assert Settings.model_fields["preview_today"].default is None


def _guide_searches() -> list[dict[str, str]]:
    """Primeri su pune adrese stranice; web iste parametre prosleđuje API-ju."""
    urls = re.findall(r"http://localhost:3000/pretraga\?\S+", _GUIDE.read_text(encoding="utf-8"))
    return [dict(parse_qsl(urlsplit(url).query)) for url in urls]


def _guide_today() -> date:
    match = re.search(r'\$env:PREVIEW_TODAY = "([\d-]+)"', _GUIDE.read_text(encoding="utf-8"))
    assert match is not None
    return date.fromisoformat(match.group(1))


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """API kao u uputstvu: dan dolazi iz podešavanja, ne iz zamene zavisnosti."""
    from travelapi.app import app
    from travelapi.config import settings

    monkeypatch.setattr(settings, "preview_today", _guide_today())
    yield TestClient(app)


@pytest.fixture
def seeded(client: TestClient) -> Iterator[None]:
    """Upis bez provere baze: `main()` prima samo bazu za pregled, a test radi nad test bazom."""
    script = runpy.run_path(str(_SCRIPT))
    try:
        assert script["seed"]()
        yield
    finally:
        assert DATABASE_URL is not None
        ids = [o.external_id for _, offers in script["preview_offers"]() for o in offers]
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute("DELETE FROM offer WHERE external_id = ANY(%s)", (ids,))
            conn.execute("DELETE FROM crawl_run WHERE scraper_version = 'preview'")
            conn.execute("DELETE FROM agency WHERE slug = %s", (script["EXAMPLE_SLUG"],))


@needs_db
@pytest.mark.database_owner
@pytest.mark.usefixtures("seeded")
def test_every_example_from_guide_finds_offers(client: TestClient) -> None:
    searches = _guide_searches()
    assert len(searches) >= 2
    bodies: list[dict[str, Any]] = []
    for params in searches:
        response = client.get("/api/search", params=params)
        assert response.status_code == 200, response.text
        bodies.append(response.json())
        assert bodies[-1]["total"] >= 1, params

    # Bar jedan primer pokazuje prevoz druge agencije, i vidi se da je izmišljen.
    options = [o for b in bodies for card in b["data"] for o in card["transportOptions"]]
    assert "PRIMER" in {name for o in options for name in o["agency"]["name"].split()}


@needs_db
@pytest.mark.database_owner
@pytest.mark.usefixtures("seeded")
def test_seeding_twice_does_not_duplicate() -> None:
    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL) as conn:
        before = conn.execute("SELECT count(*) FROM offer").fetchone()
    assert runpy.run_path(str(_SCRIPT))["seed"]()
    with psycopg.connect(DATABASE_URL) as conn:
        assert conn.execute("SELECT count(*) FROM offer").fetchone() == before
