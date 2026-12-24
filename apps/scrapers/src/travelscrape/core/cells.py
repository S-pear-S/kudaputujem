"""Brojanje ćelija i kolona tabele cena koje adapter nije pročitao.

Parse funkcije adaptera su čiste i vraćaju samo ponude; izgubljena cena bez ovoga ostaje samo
u logu. Krug otvara `counting()`, a adapter na mestu gde piše upozorenje javlja i broj. Van
kruga (testovi nad fixture-om, recon) javljanje ne radi ništa.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from travelcore.models import CellCounts

_current: ContextVar[CellCounts | None] = ContextVar("cells", default=None)


@contextmanager
def counting() -> Iterator[CellCounts]:
    counts = CellCounts()
    token = _current.set(counts)
    try:
        yield counts
    finally:
        _current.reset(token)


def price_cell(*, read: bool) -> None:
    """Ćelija sa ciframa: `read=False` kad bar jedan broj iz nje nije postao cena."""
    if (counts := _current.get()) is None:
        return
    if read:
        counts.price_cells += 1
    else:
        counts.unread_price_cells += 1


def lost_cells(texts: Iterable[str]) -> None:
    """Ćelije reda koji se preskače: svaka u kojoj stoji broj je možda cena."""
    for text in texts:
        if has_digits(text):
            price_cell(read=False)


def discarded(count: int) -> None:
    """Pročitane ćelije čije cene nisu ušle ni u jednu ponudu."""
    if (counts := _current.get()) is None:
        return
    counts.price_cells -= count
    counts.unread_price_cells += count


def column(*, dated: bool) -> None:
    if (counts := _current.get()) is None:
        return
    if dated:
        counts.columns += 1
    else:
        counts.undated_columns += 1


def has_digits(text: str) -> bool:
    return any(char.isdigit() for char in text)
