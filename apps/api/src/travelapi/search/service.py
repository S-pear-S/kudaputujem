"""Pretraga nad indeksom cena. Ista cena se sortira i prikazuje (docs/design/search-v1.md)."""

from __future__ import annotations

import time
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby
from threading import BoundedSemaphore
from typing import Any

import psycopg
from travelcore.enums import ChildAgeOn, Payable
from travelcore.surcharges import Applied, add_up, per_room

from .. import db
from ..click.service import CLICKS
from ..config import settings
from ..errors import NotFoundError, QueryTimeoutError, SearchTooBroadError
from ..pricing.display import Display, display_for
from ..pricing.exchange import Rate
from ..pricing.occupancy import ChildPricing, OccupancySolver, Party, PriceOption, Solution
from ..pricing.price_index import PRICE_OPTION_COLUMNS, known_rates, plan, price_option
from ..pricing.surcharges import (
    Amounts,
    agency_total,
    amounts,
    in_prices,
    read_mandatory,
    row_rates,
)
from . import party
from .models import (
    AccommodationOut,
    AgencyOut,
    BasePriceOut,
    DepartureOut,
    DestinationOut,
    ExchangeRateOut,
    OfferCard,
    PartyParams,
    PriceOut,
    RequestedAccommodationOut,
    RoomOut,
    SearchParams,
    SearchResponse,
    SortBy,
    SurchargeItemOut,
    TransportMode,
    TransportOptionOut,
    UnknownSurchargeOut,
)

_CENTS = Decimal("0.01")

#: Najviše ponuda prevoza uz jedan red rezultata.
_MAX_TRANSPORT_OPTIONS = 10

#: Pretraga je jedini težak javni upit. Zauzima najviše ovoliko od 10 veza, da stranica ponude,
#: predlozi mesta i odlazak na sajt agencije rade i kad su sve pretrage spore.
_MAX_CONCURRENT = 6
_slots = BoundedSemaphore(_MAX_CONCURRENT)

#: Od tih šest, pretrage cele zemlje i one bez mesta zajedno zauzimaju najviše četiri, pa mestu i
#: smeštaju uvek ostaju dve. Pretraga bez mesta traje najduže i sme da zauzme najviše tri.
_MAX_HEAVY = 4
_heavy_slots = BoundedSemaphore(_MAX_HEAVY)
_MAX_BROAD = 3
_broad_slots = BoundedSemaphore(_MAX_BROAD)

_solver = OccupancySolver()

#: Kolone indeksa iz kojih `price_fields` pravi cenu, uz `total_rsd` i `surcharges_unknown`.
PRICE_COLUMNS = """
    i.total_amount, i.currency, i.fx_rate, i.rooms_used,
    i.surcharge_amount, i.surcharge_other, i.surcharge_other_rsd
"""

FROM_BASE = """
    FROM departure d
    JOIN offer o ON o.id = d.offer_id
    JOIN source s ON s.id = o.source_id
    JOIN agency a ON a.id = o.agency_id
"""

# LEFT JOIN na indeks: termin bez cene za ovaj broj odraslih nema cenu, ali se ne gubi.
FROM = (
    FROM_BASE
    + """
    LEFT JOIN departure_price_index i ON i.departure_id = d.id AND i.pax = %(adults)s
"""
)

#: Ponuda i termin koji danas mogu da se kupe. Prošle termine isključuje pozivalac.
VISIBLE = """
    o.is_active AND s.is_enabled AND a.is_active AND d.sold_out_at IS NULL AND d.gone_at IS NULL
    AND o.last_seen_at >= now() - make_interval(hours => %(max_staleness_hours)s)
"""

#: Sam prevoz nije putovanje: izlazi samo uz ponudu smeštaja, kao njena opcija.
NOT_ONLY_TRANSPORT = "o.product_kind <> 'TRANSPORT'"

# Stanje termina i da li mu još traje rok za prikaz (docs/decisions/0006, tačka 5). Isti izraz
# koristi i stranica detalja. Prošao termin je uvek istekao, a popunjen ima prednost nad nestalim.
# Rok za popunjen i nestao važi i kad termin u međuvremenu prođe, da se već sklonjen ne vrati.
DEPARTURE_STATE = """
    CROSS JOIN LATERAL (
        SELECT CASE WHEN d.start_date < %(today)s THEN 'EXPIRED'
                    WHEN d.sold_out_at IS NOT NULL THEN 'SOLD_OUT'
                    WHEN d.gone_at IS NOT NULL THEN 'EXPIRED'
                    ELSE 'ACTIVE' END AS state,
               d.start_date >= %(today)s - %(expired_days)s::int
               AND CASE WHEN d.sold_out_at IS NOT NULL
                        THEN d.sold_out_at >= now() - make_interval(days => %(sold_out_days)s)
                        WHEN d.gone_at IS NOT NULL
                        THEN d.gone_at >= now() - make_interval(days => %(expired_days)s)
                        ELSE TRUE END AS in_time
    ) st
"""

# Isključen izvor ili agencija: i istekle i popunjene nestaju odmah.
_SHOWABLE = f"""
    CASE WHEN st.state = 'ACTIVE' THEN {VISIBLE}
         ELSE st.in_time AND s.is_enabled AND a.is_active END
"""

# Cena ne sadrži prevoz: samo smeštaj, ili aranžman sa sopstvenim prevozom.
WITHOUT_TRANSPORT = "(o.product_kind = 'ACCOMMODATION' OR d.transport_type IN ('OWN', 'NONE'))"

# Termin bez prevoza se sklanja kad ista agencija za isti smeštaj i termin nudi i svoj prevoz.
# Zamena se traži među terminima koji su već prošli sve filtere zahteva, i to sa cenom: filter
# koji isključi verziju sa prevozom tako ne može da odnese i smeštaj. U načinu OWN termini sa
# prevozom nisu ni prošli filter, pa pravilo ništa ne sklanja. Istekla ili popunjena verzija sa
# prevozom ne sklanja aktivan smeštaj.
#
# Uslov na `c` je unutar NOT EXISTS, a ne `OR` ispred njega: samo tako ga Postgres izvršava kao
# jedno spajanje, umesto da za svaki red čita ceo skup (docs/design/brzina-v1.md).
#
# Kroz ove korake prolaze svi vidljivi termini, pa nose samo kolone za filter i sortiranje. Sa
# naslovima i sobama bi skup izašao iz radne memorije na disk.
#
# Neaktivan termin izlazi samo kad ponuda nema nijedan aktivan koji odgovara filterima.
_SHOWN = f"""
    matching AS (
        SELECT o.id, o.agency_id, o.accommodation_id, o.last_seen_at,
               d.id AS departure_id, d.start_date, d.nights,
               NOT {WITHOUT_TRANSPORT} AS transport_included, i.total_rsd,
               i.surcharges_unknown, st.state,
               bool_or(st.state = 'ACTIVE') OVER (PARTITION BY o.id) AS offer_is_active
        {FROM} {DEPARTURE_STATE} WHERE {{where}}
    ), candidate AS (
        SELECT * FROM matching WHERE state = 'ACTIVE' OR NOT offer_is_active
    ), shown AS (
        SELECT * FROM candidate c
        WHERE NOT EXISTS (
            SELECT 1 FROM candidate t
            WHERE NOT c.transport_included
              AND t.transport_included AND t.total_rsd IS NOT NULL
              AND t.agency_id = c.agency_id AND t.accommodation_id = c.accommodation_id
              AND t.start_date = c.start_date AND t.nights = c.nights
              AND (t.offer_is_active OR NOT c.offer_is_active)
        )
    )
"""

# Isti filteri, za sastav koji indeks ne nosi. Cenu i sve što od nje zavisi, i da li ponuda ima
# aktivan termin, računa `party.py`, jer filter cene ide pre toga. Termin više od granice znači
# preširoku pretragu, pa se čita jedan više.
_PARTY_CANDIDATES = f"""
    SELECT o.id, o.agency_id, o.accommodation_id, o.last_seen_at,
           d.id AS departure_id, d.start_date, d.nights,
           NOT {WITHOUT_TRANSPORT} AS transport_included, st.state, s.child_age_on
    {FROM_BASE} {DEPARTURE_STATE} WHERE {{where}}
    LIMIT %(candidate_limit)s
"""


@contextmanager
def _slot(slots: BoundedSemaphore, timeout: float) -> Iterator[None]:
    if not slots.acquire(timeout=timeout):
        raise QueryTimeoutError
    try:
        yield
    finally:
        slots.release()


@contextmanager
def _search_slot(params: SearchParams, timeout: float) -> Iterator[None]:
    if params.accommodation_id is not None:
        limits = [_slots]
    elif not params.has_destination:
        limits = [_broad_slots, _heavy_slots, _slots]
    elif _is_country(params, timeout):
        limits = [_heavy_slots, _slots]
    else:
        limits = [_slots]
    # Od najužeg ograničenja: pretraga koja čeka svoj red tako ne drži mesto ostalima.
    with ExitStack() as held:
        for slots in limits:
            held.enter_context(_slot(slots, timeout))
        yield


def _is_country(params: SearchParams, timeout: float) -> bool:
    """Poseban kratak upit: odluka mora da padne pre nego što pretraga zauzme vezu."""
    with db.public_transaction(timeout) as conn:
        row = conn.execute(
            """
            SELECT 1 FROM destination
            WHERE (id = %(id)s OR slug = %(slug)s) AND kind = 'COUNTRY'
            """,
            {"id": params.destination_id, "slug": params.destination_slug},
        ).fetchone()
    return row is not None


def search(
    params: SearchParams,
    today: date,
    *,
    timeout: float | None = None,
    solver_deadline: float | None = None,
) -> SearchResponse:
    """`today` zadaje pozivalac: od njega zavisi šta je prošlo, a test mora da bude ponovljiv.

    `timeout` je drugi rok upita: duži za zagrevanje keša, a kraći za predloge, kojima je ostatak
    zajedničkog roka (`suggestions.py`). `solver_deadline` je trenutak (`time.monotonic()`) posle
    kog solver odustaje i kad njegov rok još nije istekao: predlozi tako dele jedan rok.
    """
    timeout = settings.public_query_timeout_seconds if timeout is None else timeout
    with _search_slot(params, timeout), db.public_transaction(timeout) as conn:
        # Zbir i stranica moraju da vide isto stanje i kad ingest upisuje između dva upita.
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        root = _requested_destination(conn, params)
        accommodation = _requested_accommodation(conn, params)
        if accommodation is not None:
            params = params.model_copy(update={"accommodation_id": accommodation.id})
        display = display_for(conn, params.currency)
        if params.has_party:
            return _party_search(
                conn, params, today, root, accommodation, display, solver_deadline
            )
        where, args = _filters(conn, params, today, root, display)
        shown = _SHOWN.format(where=where)

        direction = params.sort_dir.sql
        # Kod iste cene prvo ide ona bez nepoznate doplate, u oba smera.
        known_first = "surcharges_unknown, " if params.sort_by is SortBy.PRICE else ""
        order = (
            f"offer_is_active DESC, {params.sort_by.sql} {direction} NULLS LAST, {known_first}id"
        )
        # Ponudu predstavlja najjeftiniji termin, a kod sortiranja po datumu prvi po redu. Termin
        # bez cene je na redu tek kad ponuda nema nijedan sa cenom; takva se broji, a ne izlazi.
        shown_first = f"start_date {direction}, " if params.sort_by is SortBy.DATE else ""
        found = conn.execute(
            f"""
            WITH {shown}, chosen AS MATERIALIZED (
                SELECT DISTINCT ON (id)
                       *, count(total_rsd) OVER (PARTITION BY id) AS matching_departures
                FROM shown
                ORDER BY id, total_rsd IS NULL, {shown_first}total_rsd, surcharges_unknown,
                         start_date, departure_id
            ), totals AS (
                SELECT count(*) FILTER (WHERE offer_is_active) AS matching,
                       count(*) FILTER (WHERE offer_is_active AND total_rsd IS NOT NULL) AS priced,
                       count(*) FILTER (
                           WHERE NOT offer_is_active AND total_rsd IS NOT NULL
                       ) AS unavailable,
                       count(DISTINCT agency_id) FILTER (WHERE total_rsd IS NOT NULL) AS agencies
                FROM chosen
            ), page AS (
                SELECT *, row_number() OVER (ORDER BY {order}) AS position
                FROM chosen WHERE total_rsd IS NOT NULL
                ORDER BY {order}
                LIMIT %(limit)s OFFSET %(offset)s
            ), card AS (
                SELECT page.*, o.title, o.slug, o.url, o.destination_id,
                       a.name AS agency_name, a.slug AS agency_slug,
                       d.end_date, d.transport_type, d.departure_place_raw,
                       COALESCE(d.board_type, o.board_type) AS board_type,
                       {PRICE_COLUMNS}, i.plan,
                       acc.name AS accommodation_name, acc.stars,
                       dest.name_sr AS destination_name, dest.slug AS destination_slug,
                       dest.country_code,
                       {CLICKS.format(offer="page.id")}
                FROM page
                JOIN offer o ON o.id = page.id
                JOIN agency a ON a.id = o.agency_id
                JOIN departure d ON d.id = page.departure_id
                JOIN departure_price_index i ON i.departure_id = d.id AND i.pax = %(adults)s
                LEFT JOIN accommodation acc ON acc.id = o.accommodation_id
                LEFT JOIN destination dest ON dest.id = o.destination_id
            )
            SELECT * FROM totals LEFT JOIN card ON TRUE ORDER BY position
            """,  # nosec B608  # uslovi su konstante, a kolona i smer iz enuma
            {
                **args,
                "limit": params.page_size,
                "offset": (params.page - 1) * params.page_size,
            },
        ).fetchall()
        counts = found[0]
        # Zbir stiže i kad je strana prazna, u jednom redu bez ponude.
        rows = with_surcharges(conn, [row for row in found if row["id"] is not None])
        surcharges_in_prices = in_prices(conn)

        options: dict[int, list[TransportOptionOut]] = {}
        if params.transport_mode is TransportMode.AGENCY:
            options = transport_options(
                conn,
                [
                    r["departure_id"]
                    for r in rows
                    if r["offer_is_active"] and not r["transport_included"]
                ],
                args,
                params,
                display,
            )

    total: int = counts["priced"]
    listed: int = total + counts["unavailable"]
    return SearchResponse(
        exchange_rate=exchange_rate_out(display),
        surcharges_in_prices=surcharges_in_prices,
        destination=root,
        accommodation=accommodation,
        data=[_card(row, params, display, options.get(row["departure_id"], [])) for row in rows],
        total=total,
        page=params.page,
        page_size=params.page_size,
        total_pages=-(-listed // params.page_size),
        has_next=params.page * params.page_size < listed,
        unpriced_offers=counts["matching"] - total,
        unavailable_offers=counts["unavailable"],
        agency_count=counts["agencies"],
    )


def _party_search(
    conn: psycopg.Connection[db.Row],
    params: SearchParams,
    today: date,
    root: DestinationOut | None,
    accommodation: RequestedAccommodationOut | None,
    display: Display,
    solver_deadline: float | None = None,
) -> SearchResponse:
    """Pretraga sa decom ili brojem soba (docs/design/search-v2.md, odeljak 4)."""
    where, args = _filters(conn, params, today, root, display, with_price=False)
    limit = settings.search_party_max_candidates
    rows = conn.execute(
        _PARTY_CANDIDATES.format(where=where),  # nosec B608  # uslovi su konstante
        {**args, "candidate_limit": limit + 1},
    ).fetchall()
    if len(rows) > limit:
        raise SearchTooBroadError
    candidates = _priced(
        conn, params, [party.Candidate.from_row(row) for row in rows], solver_deadline
    )
    candidates = party.within_price(
        candidates,
        None if params.price_min is None else display.to_rsd(params.price_min),
        None if params.price_max is None else display.to_rsd(params.price_max),
    )
    candidates = party.drop_replaced_by_transport(party.shown_departures(candidates))
    chosen = party.choose(candidates, params.sort_by, params.sort_dir)
    totals = party.page(
        chosen,
        params.sort_by,
        params.sort_dir,
        params.page_size,
        (params.page - 1) * params.page_size,
    )

    details = _card_details(conn, [c.candidate.departure_id for c in totals.page], args)
    cards = with_surcharges(
        conn, [_party_row(c, details[c.candidate.departure_id]) for c in totals.page]
    )
    options: dict[int, list[TransportOptionOut]] = {}
    if params.transport_mode is TransportMode.AGENCY:
        options = transport_options(
            conn,
            [
                r["departure_id"]
                for r in cards
                if r["offer_is_active"] and not r["transport_included"]
            ],
            args,
            params,
            display,
        )

    listed = totals.priced + totals.unavailable
    return SearchResponse(
        exchange_rate=exchange_rate_out(display),
        surcharges_in_prices=in_prices(conn),
        destination=root,
        accommodation=accommodation,
        data=[_card(row, params, display, options.get(row["departure_id"], [])) for row in cards],
        total=totals.priced,
        page=params.page,
        page_size=params.page_size,
        total_pages=-(-listed // params.page_size),
        has_next=params.page * params.page_size < listed,
        unpriced_offers=totals.matching - totals.priced,
        unavailable_offers=totals.unavailable,
        agency_count=totals.agencies,
    )


def _priced(
    conn: psycopg.Connection[db.Row],
    params: SearchParams,
    candidates: list[party.Candidate],
    solver_deadline: float | None = None,
) -> list[party.Candidate]:
    """Cena svakog termina za traženi sastav, u RSD po kursu iz indeksa. Rad solvera ima
    granicu: preko nje odgovor je 422, nikad deo rezultata. Granica obuhvata i čitanje cena
    (bezbednost-v2 A2). `solver_deadline` je raniji zajednički rok, ako ga ima."""
    deadline = time.monotonic() + settings.search_party_max_solver_seconds
    if solver_deadline is not None:
        deadline = min(deadline, solver_deadline)
    by_departure = price_options(conn, [c.departure_id for c in candidates])
    offers = read_mandatory(conn, list({c.offer_id for c in candidates}))
    surcharges = {c.departure_id: offers[c.offer_id].of(c.departure_id) for c in candidates}
    rates = rates_for(conn, by_departure, surcharges.values())
    solved: SolvedPrices = {}
    priced = []
    for candidate in candidates:
        prices = by_departure.get(candidate.departure_id, [])
        found = party_price(
            rates,
            prices,
            candidate.child_age_on,
            params,
            candidate.nights,
            surcharges[candidate.departure_id],
            solved,
        )
        if time.monotonic() >= deadline:
            raise SearchTooBroadError
        if found is not None:
            candidate = candidate.priced(*found)
        priced.append(candidate)
    return priced


def price_options(
    conn: psycopg.Connection[db.Row], departure_ids: list[int]
) -> dict[int, list[PriceOption]]:
    """Cene termina za solver, po `departure_id`."""
    options = conn.execute(
        f"""
        SELECT p.departure_id, {PRICE_OPTION_COLUMNS}
        FROM price_option p WHERE p.departure_id = ANY(%(ids)s)
        ORDER BY p.departure_id, p.id
        """,  # nosec B608  # umeće se samo konstanta
        {"ids": departure_ids},
    ).fetchall()
    return {
        departure_id: [price_option(row) for row in group]
        for departure_id, group in groupby(options, key=lambda row: row["departure_id"])
    }


def rates_for(
    conn: psycopg.Connection[db.Row],
    options: Mapping[int, list[PriceOption]],
    surcharges: Iterable[Applied],
) -> dict[str, Rate]:
    """Kurs svake valute u kojoj je neka od ovih cena ili njihovih obaveznih doplata."""
    currencies = {price.currency for prices in options.values() for price in prices}
    currencies |= {s.currency for a in surcharges for s in a.surcharges if s.currency and s.amount}
    return known_rates(conn, currencies)


#: Rešenja solvera u jednom zahtevu, po tačnom ulazu (`_solve_key`).
SolvedPrices = dict[tuple[object, ...], Solution | None]


def _solve_key(
    prices: list[PriceOption], who: Party, nights: int, room_surcharge: Decimal
) -> tuple[object, ...]:
    """Ceo ulaz solvera, sa redosledom cena: isti ključ znači isti poziv `solve()`, pa i isto
    rešenje (solver je čista funkcija ulaza). Iznos ide kao tekst, jer `Decimal ==` ne vidi
    skalu."""
    return (
        nights,
        str(room_surcharge),
        who.adults,
        who.child_ages,
        who.rooms,
        tuple(
            (
                o.room_code,
                o.room_name,
                o.capacity_adults,
                o.capacity_extra,
                o.capacity_total,
                o.slot,
                o.pricing_basis,
                str(o.amount),
                o.currency,
                o.child_age_from,
                o.child_age_to,
                o.min_paying,
            )
            for o in prices
        ),
    )


def party_price(
    rates: Mapping[str, Rate],
    prices: list[PriceOption],
    child_age_on: ChildAgeOn,
    params: PartyParams,
    nights: int,
    surcharges: Applied,
    solved: SolvedPrices | None = None,
) -> tuple[Solution, Amounts] | None:
    """Cena termina za traženi sastav, sa obaveznim doplatama, po kursu iz indeksa.

    `None` kad sastav ne staje u sobe ili za valutu nema kursa. `rates` su pročitani pre solvera
    (`rates_for`), pa on ne drži vezu (bezbednost-v2 A1). `solved` čuva rešenja istog zahteva:
    termini sa istim cenama i istim sastavom ne računaju se ponovo (brzina-v1.md, 3.3); redosled
    pretrage u solveru se ne menja. Doplate se računaju za sve putnike, i za decu.
    """
    if not prices or prices[0].currency not in rates:
        return None
    in_rsd = {code: rate.rsd for code, rate in rates.items()}
    room = per_room(surcharges, nights=nights, rates=in_rsd, currency=prices[0].currency)
    if params.assumed_child_age is None:
        adults, ages = party.ages_for(child_age_on, params.adults, params.child_ages)
    else:  # uzrast nije poznat, pa ni rođendan tokom boravka (ADR 0006 tačka 34)
        adults, ages = params.adults, params.ages
    who = Party(adults=adults, child_ages=party.compress_ages(prices, ages), rooms=params.rooms)
    if solved is None:
        solution = _solver.solve(prices, who, nights, room)
    else:
        key = _solve_key(prices, who, nights, room)
        if key in solved:
            solution = solved[key]
        else:
            solution = solved[key] = _solver.solve(prices, who, nights, room)
    if solution is None:
        return None
    totals = add_up(
        surcharges,
        travellers=params.party_size,
        nights=nights,
        rooms=solution.room_count,
        rates=in_rsd,
    )
    fx_rate = in_rsd[solution.currency]
    return solution, amounts(solution.total, solution.currency, fx_rate, totals)


def _card_details(
    conn: psycopg.Connection[db.Row], departure_ids: list[int], args: dict[str, Any]
) -> dict[int, db.Row]:
    """Podaci za prikaz, samo za termine na strani."""
    rows = conn.execute(
        f"""
        SELECT d.id AS departure_id, o.title, o.slug, o.url, o.destination_id,
               a.name AS agency_name, a.slug AS agency_slug,
               d.end_date, d.transport_type, d.departure_place_raw,
               COALESCE(d.board_type, o.board_type) AS board_type,
               acc.name AS accommodation_name, acc.stars,
               dest.name_sr AS destination_name, dest.slug AS destination_slug,
               dest.country_code,
               {CLICKS.format(offer="o.id")}
        FROM departure d
        JOIN offer o ON o.id = d.offer_id
        JOIN agency a ON a.id = o.agency_id
        LEFT JOIN accommodation acc ON acc.id = o.accommodation_id
        LEFT JOIN destination dest ON dest.id = o.destination_id
        WHERE d.id = ANY(%(departure_ids)s)
        """,  # nosec B608  # umeću se samo konstante
        {**args, "departure_ids": departure_ids},
    ).fetchall()
    return {row["departure_id"]: row for row in rows}


def _party_row(chosen: party.Chosen, details: db.Row) -> dict[str, Any]:
    """Isti ključevi kao red iz SQL pretrage, da `_card` radi za oba puta."""
    c = chosen.candidate
    assert c.solution is not None and c.amounts is not None  # na strani su samo termini sa cenom
    return {
        **details,
        "id": c.offer_id,
        "last_seen_at": c.last_seen_at,
        "start_date": c.start_date,
        "nights": c.nights,
        "state": c.state,
        "offer_is_active": c.offer_is_active,
        "transport_included": c.transport_included,
        "matching_departures": chosen.matching_departures,
        **vars(c.amounts),
        "rooms_used": c.solution.room_count,
        "plan": plan(c.solution),
        "child_pricing": c.solution.child_pricing,
        "child_age_on": c.child_age_on,
    }


def _filters(
    conn: psycopg.Connection[db.Row],
    params: SearchParams,
    today: date,
    root: DestinationOut | None,
    display: Display,
    *,
    with_price: bool = True,
) -> tuple[str, dict[str, Any]]:
    """`with_price=False`: granice cene primenjuje pozivalac, jer cena nije u indeksu."""
    conditions = [
        _SHOWABLE,
        NOT_ONLY_TRANSPORT,
    ]
    args: dict[str, Any] = {
        "adults": params.adults,
        "max_staleness_hours": settings.search_max_staleness_hours,
        "today": today,
        "expired_days": settings.expired_shown_days,
        "sold_out_days": settings.sold_out_shown_days,
    }
    if params.accommodation_id is not None:
        conditions.append("o.accommodation_id = %(accommodation_id)s")
        args["accommodation_id"] = params.accommodation_id
    date_from, date_to = params.departure_window
    if date_from is not None:
        conditions.append("d.start_date >= %(date_from)s")
        args["date_from"] = date_from
    if date_to is not None:
        conditions.append("d.start_date <= %(date_to)s")
        args["date_to"] = date_to
    if params.transport_mode is TransportMode.OWN:
        conditions.append(WITHOUT_TRANSPORT)
    if params.transport_type is not None:
        conditions.append("d.transport_type = %(transport_type)s")
        args["transport_type"] = params.transport_type.value
    if params.board_type is not None:
        conditions.append("COALESCE(d.board_type, o.board_type) = %(board_type)s")
        args["board_type"] = params.board_type.value
    if params.nights_min is not None:
        conditions.append("d.nights >= %(nights_min)s")
        args["nights_min"] = params.nights_min
    if params.nights_max is not None:
        conditions.append("d.nights <= %(nights_max)s")
        args["nights_max"] = params.nights_max
    # Poredi se isti iznos po kom se sortira. Termin bez cene ovde otpada, pa se i ne broji.
    if params.price_min is not None and with_price:
        conditions.append("i.total_rsd >= %(price_min)s")
        args["price_min"] = display.to_rsd(params.price_min)
    if params.price_max is not None and with_price:
        conditions.append("i.total_rsd <= %(price_max)s")
        args["price_max"] = display.to_rsd(params.price_max)
    if root is not None:
        conditions.append("o.destination_id = ANY(%(destination_ids)s)")
        args["destination_ids"] = _destination_subtree(conn, root.id)
    return " AND ".join(conditions), args


def _requested_destination(
    conn: psycopg.Connection[db.Row], params: SearchParams
) -> DestinationOut | None:
    if not params.has_destination:
        return None
    column = "id = %(id)s" if params.destination_id is not None else "slug = %(slug)s"
    row = conn.execute(
        # nosec ispod: `column` je jedna od dve konstante iznad.
        f"SELECT id, name_sr, slug, country_code FROM destination WHERE {column}",  # nosec B608
        {"id": params.destination_id, "slug": params.destination_slug},
    ).fetchone()
    if row is None:
        raise NotFoundError("Odredište", code="destination_not_found")
    return DestinationOut(**row)


def _requested_accommodation(
    conn: psycopg.Connection[db.Row], params: SearchParams
) -> RequestedAccommodationOut | None:
    """Traženi smeštaj, ili onaj u koji je u međuvremenu spojen."""
    if params.accommodation_id is None:
        return None
    row = conn.execute(
        """
        SELECT COALESCE(target.id, a.id) AS id, COALESCE(target.name, a.name) AS name
        FROM accommodation a LEFT JOIN accommodation target ON target.id = a.merged_into_id
        WHERE a.id = %(id)s
        """,
        {"id": params.accommodation_id},
    ).fetchone()
    if row is None:
        raise NotFoundError("Smeštaj", code="accommodation_not_found")
    return RequestedAccommodationOut(**row)


def _destination_subtree(conn: psycopg.Connection[db.Row], root_id: int) -> list[int]:
    """Destinacija sa svim podređenim mestima."""
    rows = conn.execute(
        """
        WITH RECURSIVE subtree AS (
            SELECT id FROM destination WHERE id = %(id)s
            UNION
            SELECT d.id FROM destination d JOIN subtree t ON d.parent_id = t.id
        )
        SELECT id FROM subtree
        """,
        {"id": root_id},
    ).fetchall()
    return [row["id"] for row in rows]


def transport_options(
    conn: psycopg.Connection[db.Row],
    departure_ids: list[int],
    args: dict[str, Any],
    params: PartyParams,
    display: Display,
) -> dict[int, list[TransportOptionOut]]:
    """Prevoz drugih agencija za date termine, po `departure_id`.

    Pravilo i njegova ograničenja: docs/design/search-v1.md, odeljak 8. Iz svake ponude
    prevoza uzima se prvi polazak od noći pre početka do poslednjeg dana termina.

    Sa decom ili brojem soba cena je zbir sedišta, po jedno za svakog putnika; broj soba na
    prevoz ne utiče (search-v2.md, odeljak 4). Dete plaća sedište kao odrasli. Doplate se računaju
    posebno, jer se doplata po rezervaciji ne množi brojem putnika.
    """
    if not departure_ids:
        return {}
    if params.has_party:
        args = {**args, "adults": 1}
    rows = conn.execute(
        f"""
        WITH RECURSIVE shown AS (
            SELECT d.id, d.start_date, d.end_date, o.agency_id, o.destination_id
            FROM departure d JOIN offer o ON o.id = d.offer_id
            WHERE d.id = ANY(%(departure_ids)s)
        ), upward AS (
            SELECT destination_id AS root, destination_id AS id
            FROM shown WHERE destination_id IS NOT NULL
            UNION
            SELECT u.root, p.parent_id
            FROM upward u JOIN destination p ON p.id = u.id
            WHERE p.parent_id IS NOT NULL
        )
        SELECT shown.id AS for_departure_id, best.*
        FROM shown CROSS JOIN LATERAL (
            SELECT * FROM (
                SELECT DISTINCT ON (o.id)
                       o.id, o.title, o.url, o.last_seen_at,
                       a.name AS agency_name, a.slug AS agency_slug,
                       d.id AS departure_id, d.start_date, d.end_date, d.nights,
                       d.transport_type, COALESCE(d.board_type, o.board_type) AS board_type,
                       d.departure_place_raw, i.total_rsd, i.surcharges_unknown, {PRICE_COLUMNS}
                {FROM}
                WHERE {VISIBLE}
                  AND o.product_kind = 'TRANSPORT'
                  AND o.agency_id <> shown.agency_id
                  AND d.start_date BETWEEN shown.start_date - 1 AND shown.end_date
                  AND d.start_date >= %(today)s
                  AND o.destination_id IN (
                      SELECT u.id FROM upward u WHERE u.root = shown.destination_id
                  )
                ORDER BY o.id, d.start_date, i.total_rsd NULLS LAST, i.surcharges_unknown, d.id
            ) per_offer
            ORDER BY start_date, total_rsd NULLS LAST, surcharges_unknown, id
            LIMIT {_MAX_TRANSPORT_OPTIONS}
        ) best
        ORDER BY shown.id, best.start_date, best.total_rsd NULLS LAST, best.surcharges_unknown,
                 best.id
        """,  # nosec B608  # umeću se samo konstante
        {**args, "departure_ids": departure_ids},
    ).fetchall()

    rows = with_surcharges(conn, rows)
    if params.has_party:
        rows = [_for_all_seats(row, params.party_size) for row in rows]
        # Doplata po rezervaciji menja redosled kad putuje više njih nego što je u indeksu.
        rows.sort(
            key=lambda row: (
                row["start_date"],
                row["total_amount"] is None,
                row["total_rsd"] or 0,
                bool(row["surcharges_unknown"]),
                row["id"],
            )
        )

    options: dict[int, list[TransportOptionOut]] = {}
    for row in rows:
        price = None
        if row["total_amount"] is not None and params.has_party:
            child_pricing = ChildPricing.AS_ADULT if params.ages else None
            price = BasePriceOut(
                **price_fields(
                    row,
                    params.adults,
                    display,
                    params.ages,
                    child_pricing,
                    params.assumed_child_age,
                )
            )
        elif row["total_amount"] is not None:
            price = BasePriceOut(**price_fields(row, params.adults, display))
        options.setdefault(row["for_departure_id"], []).append(
            TransportOptionOut(
                offer_id=row["id"],
                title=row["title"],
                url=row["url"],
                last_seen_at=row["last_seen_at"],
                agency=AgencyOut(name=row["agency_name"], slug=row["agency_slug"]),
                departure=departure_out(row),
                price=price,
            )
        )
    return options


def _for_all_seats(row: db.Row, seats: int) -> db.Row:
    """Cena jednog sedišta iz indeksa, kao cena za sve putnike."""
    if row["total_amount"] is None:
        return row
    rooms = row["rooms_used"] * seats
    totals = add_up(
        row["surcharges"],
        travellers=seats,
        nights=row["nights"],
        rooms=rooms,
        rates=row_rates(row),
    )
    price = amounts(row["total_amount"] * seats, row["currency"], row["fx_rate"], totals)
    return {**row, **vars(price), "rooms_used": rooms}


def with_surcharges(conn: psycopg.Connection[db.Row], rows: Sequence[db.Row]) -> list[db.Row]:
    """Dodaje obavezne doplate svakog termina, za razlaganje cene u `price_fields`."""
    if not rows:
        return []
    found = read_mandatory(conn, list({row["id"] for row in rows}))
    return [{**row, "surcharges": found[row["id"]].of(row["departure_id"])} for row in rows]


def departure_out(row: db.Row) -> DepartureOut:
    return DepartureOut(
        departure_id=row["departure_id"],
        start_date=row["start_date"],
        end_date=row["end_date"],
        nights=row["nights"],
        transport_type=row["transport_type"],
        board_type=row["board_type"],
        departure_place_raw=row["departure_place_raw"],
    )


def price_fields(
    row: db.Row,
    adults: int,
    display: Display,
    child_ages: Sequence[int] = (),
    child_pricing: ChildPricing | None = None,
    assumed_child_age: int | None = None,
) -> dict[str, Any]:
    """Iznos u izabranoj valuti; red nosi `Amounts` iz indeksa ili solvera, `rooms_used` i
    `surcharges`.

    Prosek po osobi deli i sa decom (search-v2.md, 5.2).
    """
    total = shown_total(row, display)
    travelers = adults + len(child_ages)
    return {
        "total_amount": total,
        "per_person_amount": (total / travelers).quantize(_CENTS, rounding=ROUND_HALF_UP),
        "currency": display.currency.value,
        "agency_total_amount": agency_total(row),
        "agency_currency": row["currency"],
        "adults": adults,
        "child_ages": list(child_ages),
        "child_pricing": child_pricing,
        # Kod pretpostavljenog uzrasta dan uzrasta nije primenjen (`party_price`).
        "child_age_on": row.get("child_age_on") if child_ages and not assumed_child_age else None,
        "assumed_child_age": assumed_child_age if child_ages else None,
        **_breakdown(row, travelers, total, display),
    }


def shown_total(row: Mapping[str, Any], display: Display) -> Decimal:
    """Cena sa obaveznim doplatama u izabranoj valuti."""
    return display.amount(agency_total(row), row["currency"], row["total_rsd"])


def _breakdown(
    row: Mapping[str, Any], travellers: int, total: Decimal, display: Display
) -> dict[str, Any]:
    """Od čega je cena i gde se plaća. Ono što se plaća agenciji dobija se oduzimanjem od ukupnog,
    pa delovi uvek daju iznos koji je prikazan."""
    rates = row_rates(row)
    totals = add_up(
        row["surcharges"],
        travellers=travellers,
        nights=row["nights"],
        rooms=row["rooms_used"],
        rates=rates,
    )
    shown = replace(totals, rates={**rates, "EUR": display.eur_rsd})
    currency = display.currency.value
    on_site = shown.converted(Payable.ON_SITE, currency)
    not_stated = shown.converted(Payable.NOT_STATED, currency)
    base_rsd = (row["total_amount"] * row["fx_rate"]).quantize(_CENTS, rounding=ROUND_HALF_UP)
    return {
        "base_amount": display.amount(row["total_amount"], row["currency"], base_rsd),
        "surcharge_items": [
            SurchargeItemOut(
                name=item.surcharge.name,
                unit=item.surcharge.unit,
                payable=item.surcharge.payable,
                amount=replace(shown, items=(item,)).converted(item.surcharge.payable, currency),
                agency_amount=item.amount,
                agency_currency=item.currency,
            )
            for item in totals.items
        ],
        "unknown_surcharges": [
            UnknownSurchargeOut(
                name=unknown.surcharge.name,
                reason=unknown.reason,
                agency_amount=unknown.amount,
                agency_currency=unknown.surcharge.currency,
            )
            for unknown in totals.unknown
        ],
        "in_advance_amount": total - on_site - not_stated,
        "on_site_amount": on_site,
        "not_stated_amount": not_stated,
    }


def accommodation_out(row: db.Row) -> AccommodationOut | None:
    if row["accommodation_name"] is None:
        return None
    return AccommodationOut(name=row["accommodation_name"], stars=row["stars"])


def destination_out(row: db.Row) -> DestinationOut | None:
    if row["destination_name"] is None:
        return None
    return DestinationOut(
        id=row["destination_id"],
        name_sr=row["destination_name"],
        slug=row["destination_slug"],
        country_code=row["country_code"],
    )


def exchange_rate_out(display: Display) -> ExchangeRateOut:
    return ExchangeRateOut(
        eur_rsd=display.eur_rsd, source=display.eur_source, published=display.eur_date
    )


def price_out(
    row: db.Row,
    adults: int,
    display: Display,
    child_ages: Sequence[int] = (),
    child_pricing: ChildPricing | None = None,
    assumed_child_age: int | None = None,
) -> PriceOut:
    return PriceOut(
        **price_fields(row, adults, display, child_ages, child_pricing, assumed_child_age),
        rooms=[RoomOut(**room) for room in row["plan"]],
    )


def _card(
    row: db.Row,
    params: SearchParams,
    display: Display,
    transport_options: list[TransportOptionOut],
) -> OfferCard:
    return OfferCard(
        offer_id=row["id"],
        title=row["title"],
        slug=row["slug"],
        url=row["url"],
        last_seen_at=row["last_seen_at"],
        state=row["state"],
        agency=AgencyOut(name=row["agency_name"], slug=row["agency_slug"]),
        accommodation=accommodation_out(row),
        destination=destination_out(row),
        departure=departure_out(row),
        matching_departures=row["matching_departures"],
        price=price_out(
            row,
            params.adults,
            display,
            params.ages,
            row.get("child_pricing"),
            params.assumed_child_age,
        ),
        clicks=row["clicks"],
        transport_included=row["transport_included"],
        transport_options=transport_options,
    )
