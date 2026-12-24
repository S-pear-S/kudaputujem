"""Jedno mesto za podatke van baze: sačuvane strane, slike, kopije baze, izvoz i dnevnici.

Koren je `DATA_DIR`. Bez nje je `podaci` u korenu repoa (ovaj računar), a na serveru
`/srv/kudaputujem/podaci`. Šta gde stoji: `docs/PODACI.md`.

    python -m travelcore.storage      # napravi foldere i ispiše putanje
"""

from __future__ import annotations

import os
import re
from enum import StrEnum
from pathlib import Path

SERVER_DATA_DIR = Path("/srv/kudaputujem/podaci")
_REPO = Path(__file__).resolve().parents[4]

#: Jedan deo putanje: ime foldera ili fajla, bez kose crte, dvotačke i `..`.
_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,199}")


class DataFolder(StrEnum):
    PAGES = "strane"
    """Sačuvane strane: `strane/<izvor>/<datum>/<fajl>`."""
    IMAGES_ORIGINAL = "slike/original"
    IMAGES_READY = "slike/spremne"
    """Jedini folder koji sme da se služi javno, kad slike budu uvedene."""
    BACKUPS = "kopije"
    EXPORTS = "izvoz"
    LOGS = "dnevnici"


def data_dir() -> Path:
    if configured := os.environ.get("DATA_DIR", "").strip():
        root = Path(configured)
        if not root.is_absolute():
            # Relativna putanja bi zavisila od foldera iz kog je program pokrenut.
            raise ValueError(f"DATA_DIR mora da bude puna putanja: {configured!r}")
        return root.resolve()
    if (_REPO / "docker-compose.yml").is_file():
        return _REPO / "podaci"
    return SERVER_DATA_DIR


def data_path(folder: DataFolder, *names: str) -> Path:
    """Putanja u jednom od foldera. Ime koje bi izašlo iz njega je greška.

    Imena umeju da dođu sa tuđeg sajta (oznaka strane, ime slike), pa se ne veruje nijednom.
    """
    for name in names:
        if not _NAME.fullmatch(name):
            raise ValueError(f"nedozvoljeno ime u putanji za podatke: {name!r}")
    root = (data_dir() / folder.value).resolve()
    path = root.joinpath(*names).resolve()  # `resolve` prati i simbolički link
    if not path.is_relative_to(root):
        raise ValueError(f"putanja izlazi iz foldera {folder.value}: {names!r}")
    return path


def main() -> None:
    for folder in DataFolder:
        path = data_path(folder)
        path.mkdir(parents=True, exist_ok=True)
        print(path)


if __name__ == "__main__":
    main()
