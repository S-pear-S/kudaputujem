"""Jedan izvor obilazi najviše jedan proces na ovom računaru.

API pri pokretanju kruga zatvara krug koji je ostao otvoren, jer ne zna da li je njegov proces pao.
Brava to ovde razlikuje: operativni sistem je sam pušta kad proces padne, a dok proces radi, drugi
krug ne može da krene i da udvostruči zahteve ka istom sajtu.
"""

from __future__ import annotations

import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path


class RunInProgressError(Exception):
    """Drugi proces upravo obilazi isti izvor."""


@contextmanager
def run_lock(source_slug: str) -> Iterator[None]:
    """SQLite datoteka služi samo kao brava, jer isto radi i na Windows-u i na Linux-u."""
    path = Path(tempfile.gettempdir()) / f"travelscrape-{source_slug}.lock"
    with closing(sqlite3.connect(path, timeout=0, isolation_level=None)) as connection:
        try:
            connection.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as exc:
            raise RunInProgressError(
                f"Krug za '{source_slug}' je već u toku na ovom računaru ({path})"
            ) from exc
        yield
