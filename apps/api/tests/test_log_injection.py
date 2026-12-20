"""Tuđ tekst u logu ne sme da napravi red koji liči na naš."""

from __future__ import annotations

import io
import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

_FAKE = "INFO travelapi.app Uspesna prijava admina"


@pytest.fixture
def output() -> Iterator[io.StringIO]:
    """Ispis kakav daje običan handler, sa formatom koji koristi skreper."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    logger = logging.getLogger("travelapi")
    logger.addHandler(handler)
    yield stream
    logger.removeHandler(handler)


def _lines(output: io.StringIO) -> list[str]:
    return output.getvalue().splitlines()


@pytest.mark.parametrize("separator", ["%0d%0a", "%0a", "%0d", "%e2%80%a8", "%c2%85", "%0b"])
def test_putanja_zahteva_ne_pravi_nov_red(output: io.StringIO, separator: str) -> None:
    from travelapi.app import app

    path = f"/internal/x{separator}{_FAKE.replace(' ', '%20')}"
    assert TestClient(app).get(path).status_code == 401
    (line,) = _lines(output)
    assert line.startswith("WARNING travelapi.app Odbijen pristup")
    assert _FAKE in line  # zapis nije izgubljen, samo je u istom redu


def test_boja_terminala_i_ostali_kontrolni_znakovi(output: io.StringIO) -> None:
    logging.getLogger("travelapi.proba").warning("naslov %s", "a\x1b[2Jb\x00c\x9bd\u202ee")
    assert _lines(output) == ["WARNING travelapi.proba naslov a\\x1b[2Jb\\x00c\\x9bd\\u202ee"]


def test_nasa_slova_ostaju(output: io.StringIO) -> None:
    logging.getLogger("travelapi.proba").warning("Čačak, %s — 5 €\tĐ", "Šabac 🚌")
    assert _lines(output) == ["WARNING travelapi.proba Čačak, Šabac 🚌 — 5 €\tĐ"]


def test_poruka_izuzetka_je_uvucena(output: io.StringIO) -> None:
    """Trag greške ima više redova, pa se svaki od njih razlikuje od početka zapisa."""
    try:
        raise ValueError(f"los naslov\r\n{_FAKE}\x1b[31m")
    except ValueError:
        logging.getLogger("travelapi.proba").exception("palo")
    first, *rest = _lines(output)
    assert first == "ERROR travelapi.proba palo"
    assert any("ValueError: los naslov" in line for line in rest)
    assert all(line.startswith("    ") for line in rest)
    assert "\x1b" not in output.getvalue()


def test_skreper_ima_istu_zastitu() -> None:
    """`travelscrape.cli` je uključuje sam, bez API-ja."""
    import subprocess
    import sys

    code = (
        "import logging, travelscrape.cli;"
        f"logging.getLogger('travelscrape').warning('naslov %s', 'a\\r\\n{_FAKE}')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stderr.splitlines() == [f"WARNING travelscrape naslov a\\r\\n{_FAKE}"]
