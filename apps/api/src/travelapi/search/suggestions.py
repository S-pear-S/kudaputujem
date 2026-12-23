"""Predlozi uz praznu prvu stranu rezultata (ZADATAK 128, ADR 0006 tačka 35).

Svaki predlog menja tačno jednu stvar u traženoj pretrazi, a njegov broj je `total` te iste
pretrage, pa je jednak broju na stranici na koju vodi. Redosled:

1. datumi: +/- 1 dan, a ako tu nema ponuda +/- 3 dana (uz već uključen "+/- 1 dan" odmah +/- 3);
2. najbliže nadređeno mesto u kom ima ponuda;
3. drugi prevoz, samo kad (1) i (2) nemaju nijednu ponudu;
4. bez filtera, samo kad ni (3) nema ništa.

Sve pretrage jednog zahteva dele jedan rok: rok solvera kao jedna pretraga sa decom, i rok upita
kao jedna javna pretraga. Predlog koji ne stigne ili je preširok se izostavlja, nikad sa približnim
brojem, i tada se ne prelazi na (3) i (4) kao da je bilo nula.
"""

from __future__ import annotations

import time
from datetime import date, timedelta
from typing import Any

from psycopg.errors import QueryCanceled
from psycopg_pool import PoolTimeout
from pydantic import BaseModel

from .. import db
from ..config import settings
from ..errors import NotFoundError, QueryTimeoutError, SearchTooBroadError
from . import service
from .models import (
    DestinationOut,
    SearchParams,
    SortBy,
    SortDirection,
    SuggestionKind,
    SuggestionOut,
    SuggestionsResponse,
    TransportMode,
)

#: Pretraga koja nije stigla u rok ili je preširoka: broj nije poznat.
_MISSED = (SearchTooBroadError, QueryTimeoutError, QueryCanceled, PoolTimeout)

#: Filteri sa stranice rezultata (kartica "Filteri" u webu, `FILTER_KEYS`).
_FILTERS = ("price_min", "price_max", "nights_min", "nights_max", "board_type", "transport_type")

#: Najviše nivoa iznad traženog mesta. Hijerarhija ih ima tri ili četiri; granica čuva od petlje.
_MAX_LEVELS = 10


class _Budget:
    """Zajednički rok za sve pretrage jednog zahteva i oznaka da li je svaka stigla."""

    def __init__(self) -> None:
        start = time.monotonic()
        self.solver_deadline = start + settings.search_party_max_solver_seconds
        self.query_deadline = start + settings.public_query_timeout_seconds
        self.complete = True

    def remaining(self) -> float | None:
        left = self.query_deadline - time.monotonic()
        if left <= 0:
            self.complete = False
            return None
        return left

    def offers(self, params: SearchParams, today: date) -> int | None:
        """Broj ponuda pretrage, kao `total` na njenoj prvoj strani; `None` kad nije stigao."""
        left = self.remaining()
        if left is None:
            return None
        try:
            found = service.search(
                params, today, timeout=left, solver_deadline=self.solver_deadline
            )
        except _MISSED:
            self.complete = False
            return None
        return found.total


def normalized(params: SearchParams) -> SearchParams:
    """Strana i redosled ne menjaju broj ponuda, pa ni predloge. Isti upit sa druge strane ili
    sa drugim redosledom tako dobija isti odgovor iz keša."""
    return params.model_copy(
        update={
            "page": 1,
            "page_size": 1,
            "sort_by": SortBy.PRICE,
            "sort_dir": SortDirection.ASC,
        }
    )


def is_complete(response: BaseModel) -> bool:
    """Nepotpun odgovor se ne čuva u kešu, pa ga sledeći isti zahtev računa ponovo."""
    return isinstance(response, SuggestionsResponse) and response.complete


def suggest(params: SearchParams, today: date) -> SuggestionsResponse:
    params = normalized(params)
    budget = _Budget()
    found = [s for s in (_dates(params, today, budget), _area(params, today, budget)) if s]
    if not found and budget.complete:
        transport = _transport(params, today, budget)
        if transport is not None:
            found.append(transport)
        elif budget.complete:
            no_filters = _no_filters(params, today, budget)
            if no_filters is not None:
                found.append(no_filters)
    return SuggestionsResponse(suggestions=found, complete=budget.complete)


def _changed(params: SearchParams, **update: Any) -> SearchParams:
    return params.model_copy(update=update)


def _dates(params: SearchParams, today: date, budget: _Budget) -> SuggestionOut | None:
    if params.date_from is None and params.date_to is None:
        return None
    for days in (3,) if params.flexible_dates else (1, 3):
        window = widened(params.date_from, params.date_to, today, days)
        if window is None:
            continue  # ceo opseg je u prošlosti; širi možda nije
        date_from, date_to = window
        changed = _changed(params, date_from=date_from, date_to=date_to, flexible_dates=False)
        offers = budget.offers(changed, today)
        if offers is None:
            return None  # širi opseg se ne pokušava dok uži nije poznat
        if offers:
            return SuggestionOut(
                kind=SuggestionKind.DATES, offers=offers, date_from=date_from, date_to=date_to
            )
    return None


def widened(
    date_from: date | None, date_to: date | None, today: date, days: int
) -> tuple[date | None, date | None] | None:
    """Opseg polaska širi za `days` na obe strane, ali ne pre danas. Na najvećem datumu staje.

    `None` kad bi i prošireni opseg ceo bio u prošlosti. Granica koja nije bila zadata ostaje
    nezadata.
    """
    span = timedelta(days=days)
    if date_to is not None:
        if date_to < today - span:
            return None
        date_to = date.max if date.max - date_to < span else date_to + span
    if date_from is not None:
        # Oduzima se samo kad je `date_from` posle `today + span`, pa ne može ispod date.min.
        date_from = today if date_from - today <= span else date_from - span
    return date_from, date_to


def _area(params: SearchParams, today: date, budget: _Budget) -> SuggestionOut | None:
    if not params.has_destination:
        return None
    places = _parents(params, budget)
    for place in places or []:
        changed = _changed(params, destination_id=place.id, destination_slug=None)
        offers = budget.offers(changed, today)
        if offers is None:
            return None
        if offers:
            return SuggestionOut(kind=SuggestionKind.AREA, offers=offers, destination=place)
    return None


def _parents(params: SearchParams, budget: _Budget) -> list[DestinationOut] | None:
    """Nadređena mesta traženog, od najbližeg. `None` kad upit nije stigao u rok."""
    left = budget.remaining()
    if left is None:
        return None
    try:
        with db.public_transaction(left) as conn:
            rows = conn.execute(
                """
                WITH RECURSIVE up AS (
                    SELECT id, parent_id, 0 AS level FROM destination
                    WHERE id = %(id)s OR slug = %(slug)s
                    UNION ALL
                    SELECT d.id, d.parent_id, up.level + 1
                    FROM destination d JOIN up ON d.id = up.parent_id
                    WHERE up.level < %(max_levels)s
                )
                SELECT d.id, d.name_sr, d.slug, d.country_code, up.level
                FROM up JOIN destination d ON d.id = up.id
                ORDER BY up.level
                """,
                {
                    "id": params.destination_id,
                    "slug": params.destination_slug,
                    "max_levels": _MAX_LEVELS,
                },
            ).fetchall()
    except _MISSED:
        budget.complete = False
        return None
    if not rows:
        raise NotFoundError("Odredište", code="destination_not_found")
    return [
        DestinationOut(
            id=row["id"],
            name_sr=row["name_sr"],
            slug=row["slug"],
            country_code=row["country_code"],
        )
        for row in rows
        if row["level"] > 0
    ]


def _transport(params: SearchParams, today: date, budget: _Budget) -> SuggestionOut | None:
    """Zadata vrsta prevoza daje "bilo koji prevoz"; bez nje prevoz agencije daje samostalan
    prevoz, i obrnuto. Vrsta uz samostalan prevoz ostaje kakva je, da se menja samo način."""
    if params.transport_mode is TransportMode.AGENCY and params.transport_type is not None:
        changed = _changed(params, transport_type=None)
    elif params.transport_mode is TransportMode.AGENCY:
        changed = _changed(params, transport_mode=TransportMode.OWN)
    else:
        changed = _changed(params, transport_mode=TransportMode.AGENCY)
    offers = budget.offers(changed, today)
    if not offers:
        return None
    return SuggestionOut(
        kind=SuggestionKind.TRANSPORT,
        offers=offers,
        transport_mode=changed.transport_mode,
        transport_type=changed.transport_type,
    )


def _no_filters(params: SearchParams, today: date, budget: _Budget) -> SuggestionOut | None:
    if all(getattr(params, name) is None for name in _FILTERS):
        return None
    changed = _changed(params, **dict.fromkeys(_FILTERS))
    if changed == _changed(params, transport_type=None) and (
        params.transport_mode is TransportMode.AGENCY
    ):
        return None  # isto što i "bilo koji prevoz", koji je već bez ponuda
    offers = budget.offers(changed, today)
    if not offers:
        return None
    return SuggestionOut(kind=SuggestionKind.NO_FILTERS, offers=offers)
