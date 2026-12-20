"""Zagrevanje keša: najčešće pretrage se izračunaju u pozadini, pa ih posetilac dobija odmah.

Pretraga bez mesta na 300 izvora traje duže od javnog roka, pa bez ovoga uvek daje 503
(docs/design/brzina-v1.md, odeljak 7).

Radi u svakom API procesu, jer svaki ima svoj keš. Zato ne kreće iz rute koja završi krug, nego
kad proces primeti novu verziju podataka; tako hvata i nov kurs i nov dan. Odgovor u kešu važi 25
minuta, pa se spisak povremeno i obnavlja.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Hashable, Iterator
from contextlib import contextmanager
from datetime import date
from functools import partial

import psycopg

from . import db
from .config import settings
from .errors import QueryTimeoutError
from .response_cache import cache
from .search.models import SearchParams
from .search.router import today_in_belgrade
from .search.service import search

log = logging.getLogger(__name__)

#: Države i mesta sa najviše ponuda. O posetiocima se ništa ne beleži.
_COUNTRIES = 10
_PLACES = 20
#: Za mesta samo podrazumevano dvoje: pretraga mesta je brza i bez keša.
_ADULTS = (2, 1, 3, 4)


def popular_searches() -> list[SearchParams]:
    """Najvažnije je prvo. Upiti su isti kao iz forme: mesto po `slug`, ostalo podrazumevano."""
    with db.transaction() as conn:
        rows = conn.execute(
            """
            WITH RECURSIVE offers AS (
                SELECT o.destination_id AS id, count(*) AS total
                FROM offer o JOIN source s ON s.id = o.source_id
                WHERE o.is_active AND s.is_enabled AND o.product_kind <> 'TRANSPORT'
                  AND o.destination_id IS NOT NULL
                GROUP BY o.destination_id
                UNION ALL
                SELECT d.parent_id, offers.total
                FROM offers JOIN destination d ON d.id = offers.id
                WHERE d.parent_id IS NOT NULL
            )
            SELECT slug, is_country FROM (
                SELECT d.slug, d.kind = 'COUNTRY' AS is_country,
                       row_number() OVER (
                           PARTITION BY d.kind = 'COUNTRY' ORDER BY sum(offers.total) DESC, d.slug
                       ) AS position
                FROM offers JOIN destination d ON d.id = offers.id
                GROUP BY d.id
            ) ranked
            WHERE position <= CASE WHEN is_country THEN %(countries)s ELSE %(places)s END
            ORDER BY is_country DESC, position
            """,
            {"countries": _COUNTRIES, "places": _PLACES},
        ).fetchall()
    heavy = [None, *(row["slug"] for row in rows if row["is_country"])]
    places = [row["slug"] for row in rows if not row["is_country"]]
    wanted = [(slug, adults) for slug in heavy for adults in _ADULTS]
    wanted += [(slug, _ADULTS[0]) for slug in places]
    return [
        SearchParams.model_validate({"destinationSlug": slug, "adults": adults})
        for slug, adults in wanted
    ]


def warm_up(today: date, outdated: Callable[[], bool]) -> int:
    """Računa jednu po jednu, da ne uspori posetioce. Vraća koliko ih je uspelo."""
    done = 0
    timeout = settings.warm_up_query_timeout_seconds
    for params in popular_searches():
        if outdated():
            break
        try:
            cache.refresh(
                (params, today), partial(search, params, today, timeout=timeout), timeout=timeout
            )
            done += 1
        except (psycopg.Error, QueryTimeoutError) as error:
            log.warning(
                "Zagrevanje keša: pretraga %s, %d odraslih nije uspela: %s",
                params.destination_slug or "bez mesta",
                params.adults,
                type(error).__name__,
            )
    return done


class Schedule:
    """Zagreva se kad podaci posle promene miruju `quiet` sekundi, i ponovo na svakih `every`.

    Noću se završi mnogo krugova jedan za drugim, a svaki briše keš.
    """

    def __init__(self, quiet: float, every: float) -> None:
        self._quiet = quiet
        self._every = every
        self._seen: Hashable = None
        self._seen_at = 0.0
        self._warmed: Hashable = None
        self._warmed_at = 0.0

    def due(self, state: Hashable, now: float) -> bool:
        if state != self._seen:
            self._seen, self._seen_at = state, now
        if now - self._seen_at < self._quiet:
            return False
        return state != self._warmed or now - self._warmed_at >= self._every

    def done(self, state: Hashable, started_at: float) -> None:
        self._warmed, self._warmed_at = state, started_at


# Za koje podatke i dan je spisak poslednji put izračunat u ovom procesu.
_warmed_for: tuple[Hashable, date] | None = None


def _current_state() -> tuple[Hashable, date]:
    return cache.current_version(), today_in_belgrade()


def is_enabled() -> bool:
    return settings.warm_up_cache and settings.response_cache_seconds > 0


def is_warm() -> bool:
    """Verzija se čita iz baze: odmah posle kruga keš još pamti staru, pa bi izgledao zagrejan."""
    state = cache.current_version(fresh=True), today_in_belgrade()
    return _warmed_for == state


def _run(stop: threading.Event) -> None:
    global _warmed_for
    schedule = Schedule(settings.warm_up_quiet_seconds, settings.warm_up_every_seconds)

    def outdated(since: Hashable) -> bool:
        return stop.is_set() or _current_state() != since

    while not stop.wait(settings.response_cache_check_seconds):
        try:
            current, started = _current_state(), time.monotonic()
            if not schedule.due(current, started):
                continue
            done = warm_up(current[1], partial(outdated, current))
            schedule.done(current, started)
            _warmed_for = current
            log.info("Keš zagrejan: %d pretraga za %.0f s", done, time.monotonic() - started)
        except Exception:  # nit mora da preživi svaku grešku, inače zagrevanje tiho prestane
            log.exception("Zagrevanje keša nije uspelo")


@contextmanager
def background_warm_up() -> Iterator[None]:
    """Nit koja radi dok radi API."""
    if not is_enabled():
        yield
        return
    stop = threading.Event()
    threading.Thread(target=_run, args=(stop,), name="zagrevanje", daemon=True).start()
    try:
        yield
    finally:
        stop.set()
