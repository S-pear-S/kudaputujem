"""Tuđ tekst u logu ne sme da napravi nov red ni da upravlja terminalom.

Naslov sa sajta agencije i putanja zahteva mogu da sadrže prelom reda, pa bi se u logu pojavio
red koji liči na naš (log injection). Zato se čisti svaki zapis, a ne svako mesto koje loguje:
jedno zaboravljeno mesto bilo bi dovoljno.
"""

from __future__ import annotations

import io
import logging
import traceback
from typing import Any

_INDENT = "    "


def escape(text: str) -> str:
    """Kontrolni znakovi, prelomi reda i nevidljivi znakovi za smer pisanja postaju `\\x0a`.

    Tab ostaje: ne menja ni red ni ono što je već ispisano."""
    if text.isprintable():
        return text
    return "".join(
        char if char.isprintable() or char in "\t\u200d\ufe0f" else _escaped(char) for char in text
    )


def _escaped(char: str) -> str:
    return char.encode("unicode_escape").decode("ascii")


class _SafeRecord(logging.LogRecord):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.exc_info and self.exc_info[0] is not None:
            # `Formatter` koristi `exc_text` ako već postoji.
            out = io.StringIO()
            traceback.print_exception(*self.exc_info, file=out)
            lines = out.getvalue().splitlines()
            self.exc_text = "\n".join(_INDENT + escape(line) for line in lines)

    def getMessage(self) -> str:  # noqa: N802  # ime iz standardne biblioteke
        return escape(super().getMessage())


def install() -> None:
    """Važi za sve zapise posle poziva, i iz tuđih biblioteka."""
    logging.setLogRecordFactory(_SafeRecord)
