"""Vrsta smeštaja iz imena objekta, jedna za sve adaptere.

Važi vrsta čija reč stoji prva u imenu: "Hotel Vila Maria" je HOTEL, "Vila Studio X" je VILLA.
Broje se samo cele reči, i to oblici koje su adapteri čitali i pre (deo reči: "hotel" u
"hotela", "apartman" u "apartmani"), pa "Vilamar" ili "Hotelijer" više nisu vila ni hotel.

Vrsta ulazi u spajanje hotela (`_compatible` u resolveru): OTHER se ne protivi nijednoj vrsti,
pa ime koje je ranije imalo vrstu, a sad je nema, može da se spoji sa objektom s kojim se
ranije nije spajalo. Zato se reč dodaje u spisak samo uz proveru pravila 6.
"""

from __future__ import annotations

import re

from travelcore.enums import AccommodationKind

_WORDS: dict[AccommodationKind, tuple[str, ...]] = {
    AccommodationKind.HOTEL: (
        "hotel", "hotela", "hotelu", "hotelom", "hoteli", "hotele", "hotelima", "hotels",
        # Jedna reč, a čitana je kao hotel; bez nje bi bila OTHER i spajala bi se šire.
        "aparthotel",
    ),
    AccommodationKind.VILLA: ("vila", "vilama", "villa", "villas"),
    AccommodationKind.APARTMENT: (
        "apartman", "apartmana", "apartmanu", "apartmanom", "apartmani", "apartmane",
        "apartmanima", "studio", "studiom", "studios", "mezoneta", "mezonetama",
    ),
}
_KIND_OF = {word: kind for kind, words in _WORDS.items() for word in words}
# Granica reči je sve što nije slovo: razmak, cifra, znak, donja crta ("Vila_Nova", "Hotel3*").
_WORD = re.compile(
    r"(?<![^\W\d_])(" + "|".join(sorted(_KIND_OF, key=len, reverse=True)) + r")(?![^\W\d_])"
)


def accommodation_kind(name: str) -> AccommodationKind:
    match = _WORD.search(name.casefold())
    return _KIND_OF[match.group(1)] if match else AccommodationKind.OTHER
