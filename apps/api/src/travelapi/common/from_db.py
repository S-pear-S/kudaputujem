"""Generički helper za čitanje enum kolona iz baze — Odluka B, CLAUDE.md §7 korak 4.

Nepoznata vrednost se svodi na podrazumevanu, jer jedan pokvaren red ne sme da obori celu
pretragu, ali uz upozorenje u logu: tiha rezerva bi grešku iz skrepera pretvorila u nešto
uverljivo i niko ne bi saznao. Enum kolone imaju CHECK u bazi, pa se upozorenje praktično
ne javlja; ako se ipak javi, nešto zaobilazi bazu i treba da se vidi isti dan.
"""

from __future__ import annotations

import logging
from enum import Enum

log = logging.getLogger(__name__)


def from_db[E: Enum](
    enum_cls: type[E], value: str | None, *, default: E, table: str, column: str
) -> E | None:
    """`None` na ulazu vraća `None`, bez upozorenja — NULL-abilna kolona nije greška.

    `NULL` i nepoznat string su dva različita slučaja i ne smeju da daju isti rezultat.
    """
    if value is None:
        return None
    try:
        return enum_cls(value)
    except ValueError:
        log.warning(
            "Nepoznata vrednost %r za %s (tabela=%s, kolona=%s) — koristim rezervu %s",
            value,
            enum_cls.__name__,
            table,
            column,
            default,
        )
        return default
