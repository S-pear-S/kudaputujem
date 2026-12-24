"""Obavezne doplate: šta čovek treba da pogleda pre nego što uđu u cenu.

Pravila su iz `docs/design/cena-sa-doplatama-v1.md`, odeljak 2.
"""

from __future__ import annotations

import re

from .enums import SurchargeKind
from .models import OfferIn
from .normalize.text import normalize

_INCLUDED = re.compile(r"\b(uracunat|ukljuc)")
#: "nije uključena u cenu", "nisu uračunate", "ne uključuje": doplata je prava. Između smeju da
#: stoje samo reči "u cenu", jer u "nije obavezna, uključena je" uključena ostaje uključena.
_NOT_INCLUDED = re.compile(
    r"\b(nije|nisu|ne|bez)( u( \w+)? cenu)? (uracunat|ukljuc)\w*|\bneu(racunat|kljuc)\w*"
)


def surcharge_warnings(offer: OfferIn) -> list[str]:
    """Doplate koje bi mogle dva puta da uđu u cenu. Ponuda se zbog njih ne odbija."""
    return [
        f"doplata {s.name[:80]!r} je obavezna, a u tekstu piše da je u ceni: "
        f"{(s.raw_text or '')[:200]!r}"
        for s in (*offer.surcharges, *(s for d in offer.departures for s in d.surcharges))
        if s.kind is SurchargeKind.MANDATORY and says_included(s.raw_text)
    ]


def says_included(text: str | None) -> bool:
    return bool(_INCLUDED.search(_NOT_INCLUDED.sub(" ", normalize(text or ""))))
