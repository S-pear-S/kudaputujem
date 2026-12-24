"""Detalji ponude, stanje svakog termina i poređenje (docs/design/funkcije-v1.md, 1, 1.1 i B4)."""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import psycopg

from .. import db
from ..click.service import CLICKS
from ..config import settings
from ..errors import NotFoundError
from ..pricing.display import Display, DisplayCurrency, display_for
from ..pricing.exchange import Rate
from ..pricing.occupancy import PriceOption
from ..pricing.price_index import plan
from ..pricing.surcharges import in_prices
from ..search.models import AgencyOut, BasePriceOut, DepartureState, PartyParams, PriceOut
from ..search.service import (
    DEPARTURE_STATE,
    FROM,
    PRICE_COLUMNS,
    VISIBLE,
    WITHOUT_TRANSPORT,
    SolvedPrices,
    accommodation_out,
    departure_out,
    destination_out,
    exchange_rate_out,
    party_price,
    price_fields,
    price_options,
    price_out,
    rates_for,
    shown_total,
    transport_options,
    with_surcharges,
)
from .models import (
    ComparedDepartureOut,
    ComparedItemOut,
    ComparedOfferOut,
    CompareResponse,
    OfferDepartureOut,
    OfferDetail,
    OfferState,
    OtherOfferOut,
    RoomPriceOut,
    SameAccommodationOut,
    SurchargeOut,
)

# Isključen izvor ili agencija: ponuda nestaje odmah, bez roka za prikaz (ADR 0006).
_OFFER = f"""
    SELECT o.*, a.name AS agency_name, a.slug AS agency_slug,
           acc.name AS accommodation_name, acc.stars,
           dest.name_sr AS destination_name, dest.slug AS destination_slug,
           dest.country_code AS destination_country,
           o.last_seen_at >= now() - make_interval(hours => %(max_staleness_hours)s) AS is_fresh,
           {CLICKS.format(offer="o.id")}
    FROM offer o
    JOIN source s ON s.id = o.source_id AND s.is_enabled
    JOIN agency a ON a.id = o.agency_id AND a.is_active
    LEFT JOIN accommodation acc ON acc.id = o.accommodation_id
    LEFT JOIN destination dest ON dest.id = o.destination_id
    WHERE o.id = %(offer_id)s
"""

_DEPARTURES = f"""
    SELECT o.id, d.id AS departure_id, d.start_date, d.end_date, d.nights, d.transport_type,
           COALESCE(d.board_type, o.board_type) AS board_type, d.departure_place_raw, st.state,
           NOT {WITHOUT_TRANSPORT} AS transport_included,
           i.total_rsd, i.surcharges_unknown, {PRICE_COLUMNS}, i.plan, s.child_age_on
    FROM departure d
    JOIN offer o ON o.id = d.offer_id
    JOIN source s ON s.id = o.source_id
    {DEPARTURE_STATE}
    LEFT JOIN departure_price_index i ON i.departure_id = d.id AND i.pax = %(adults)s
    WHERE o.id = %(offer_id)s AND st.in_time AND (st.state <> 'ACTIVE' OR %(is_current)s)
    ORDER BY st.state <> 'ACTIVE', d.start_date, d.end_date, d.id
"""


# Termini drugih agencija za isti smeštaj.
_OTHER_DEPARTURES = f"""
               o.id, o.title, o.slug, o.url, o.last_seen_at,
               a.name AS agency_name, a.slug AS agency_slug,
               d.id AS departure_id, d.start_date, d.end_date, d.nights, d.transport_type,
               COALESCE(d.board_type, o.board_type) AS board_type, d.departure_place_raw,
               NOT {WITHOUT_TRANSPORT} AS transport_included,
               i.total_rsd, i.surcharges_unknown, {PRICE_COLUMNS},
               abs(d.start_date - %(start_date)s) AS days_apart,
               abs(d.nights - %(nights)s) AS nights_apart, s.child_age_on
        {FROM}
        WHERE {VISIBLE}
          AND o.accommodation_id = %(accommodation_id)s AND o.agency_id <> %(agency_id)s
          AND o.product_kind <> 'TRANSPORT' AND d.start_date >= %(today)s
"""

# Iz svake ponude uzima se jedan termin: sa cenom pre onog bez cene, pa najbliži po datumu
# polaska, pa po broju noćenja. Isti izbor za sastav sa decom radi `_nearest_for_party`.
_OTHER_AGENCIES = f"""
    SELECT * FROM (
        SELECT DISTINCT ON (o.id) {_OTHER_DEPARTURES}
        ORDER BY o.id, i.total_rsd IS NULL, days_apart, nights_apart, i.total_rsd,
                 i.surcharges_unknown, d.id
    ) nearest
    ORDER BY total_rsd IS NULL, days_apart, nights_apart, total_rsd, surcharges_unknown, id
"""


@dataclass
class _SolverBudget:
    """Rok rada solvera za jedan zahtev detalja ili poređenja (ZADATAK 107, PORUKA 087). Termin
    do koga se ne stigne ostaje bez procene, kao termin bez rešenja; strana radi dalje i kaže da
    procena nije izračunata za sve termine. Ovde nije 422 kao u pretrazi, jer se ponuda već zna."""

    deadline: float
    skipped: bool = False

    @classmethod
    def start(cls) -> _SolverBudget:
        return cls(time.monotonic() + settings.offer_party_max_solver_seconds)


def get_offer(
    offer_id: int,
    party: PartyParams,
    today: date,
    selected_id: int | None = None,
    currency: DisplayCurrency = DisplayCurrency.EUR,
) -> OfferDetail:
    """`today` zadaje pozivalac, kao u pretrazi. `selected_id` je termin na koji je kliknuto."""
    with _snapshot() as conn:
        display = display_for(conn, currency)
        offer = _find_offer(conn, offer_id)
        if offer is None:
            raise NotFoundError("Ponuda", code="offer_not_found")
        budget = _SolverBudget.start()  # rok obuhvata i čitanje cena
        rows = _shown_departures(conn, offer, party, today)
        inputs = _read_inputs(conn, rows, party)
        shown = [row["departure_id"] for row in rows]
        prices: defaultdict[int, list[RoomPriceOut]] = defaultdict(list)
        for row in conn.execute(
            "SELECT * FROM price_option WHERE departure_id = ANY(%(ids)s) ORDER BY id",
            {"ids": shown},
        ):
            prices[row["departure_id"]].append(_room_price(row))
        surcharges = _surcharges(conn, offer_id, shown)
        surcharges_in_prices = in_prices(conn)
        options = transport_options(
            conn,
            [
                row["departure_id"]
                for row in rows
                if row["state"] == DepartureState.ACTIVE and not row["transport_included"]
            ],
            {
                "adults": party.adults,
                "today": today,
                "max_staleness_hours": settings.search_max_staleness_hours,
            },
            party,
            display,
        )
        others = None
        if rows and offer["accommodation_id"] is not None:
            # Bez izabranog prvi u `rows`, a tu su aktivni termini ispred ostalih.
            compared_id = next(
                (r["departure_id"] for r in rows if r["departure_id"] == selected_id),
                rows[0]["departure_id"],
            )
            others = _other_departures(conn, offer, _by_id(rows, compared_id), party, today)

    # Solver radi posle transakcije, pa veza ne čeka na njega (bezbednost-v2 A1).
    rows = _priced_for(rows, inputs, party, budget)
    same_accommodation = None
    if others is not None:
        same_accommodation = _same_accommodation(
            _by_id(rows, compared_id), others, party, display, budget
        )

    departures = []
    for row in rows:
        fields = _departure_fields(row, party, display, surcharges)
        departures.append(
            OfferDepartureOut(
                **fields,
                prices=prices[row["departure_id"]],
                per_night_amount=_per_night(fields["estimate"], row["nights"]),
                transport_options=options.get(row["departure_id"], []),
            )
        )
    return OfferDetail(
        exchange_rate=exchange_rate_out(display),
        surcharges_in_prices=surcharges_in_prices,
        **_summary_fields(offer, rows),
        clicks=offer["clicks"],
        description=offer["description"],
        highlights=offer["highlights"],
        included=offer["included"],
        not_included=offer["not_included"],
        departures=departures,
        surcharges=surcharges[None] if rows else [],
        same_accommodation=same_accommodation,
        estimates_incomplete=budget.skipped,
    )


def compare(
    items: list[tuple[int, int | None]],
    party: PartyParams,
    today: date,
    currency: DisplayCurrency = DisplayCurrency.EUR,
) -> CompareResponse:
    """`items` su parovi ponuda i termin, najviše `MAX_COMPARED`. Sve ponude su iz istog stanja."""
    with _snapshot() as conn:
        display = display_for(conn, currency)
        budget = _SolverBudget.start()  # rok obuhvata i čitanje cena
        read = [
            _read_compared(conn, offer_id, departure_id, party, today)
            for offer_id, departure_id in items
        ]
        surcharges_in_prices = in_prices(conn)
    # Solver radi posle transakcije, pa veza ne čeka na njega (bezbednost-v2 A1).
    data = [
        ComparedItemOut(
            offer_id=offer_id,
            departure_id=departure_id,
            offer=_compared_offer(compared, party, display, budget),
        )
        for (offer_id, departure_id), compared in zip(items, read, strict=True)
    ]
    return CompareResponse(
        exchange_rate=exchange_rate_out(display),
        surcharges_in_prices=surcharges_in_prices,
        data=data,
        estimates_incomplete=budget.skipped,
    )


@dataclass
class _PriceInputs:
    """Što solveru treba iz baze, a nije u redu: cene termina i kurs svake njihove valute."""

    options: dict[int, list[PriceOption]]
    rates: dict[str, Rate]


@dataclass
class _Compared:
    """Jedna ponuda iz poređenja, pročitana iz baze, pre solvera."""

    offer: db.Row
    rows: list[db.Row]
    inputs: _PriceInputs
    selected_id: int | None
    surcharges: defaultdict[int | None, list[SurchargeOut]]


def _read_compared(
    conn: psycopg.Connection[db.Row],
    offer_id: int,
    departure_id: int | None,
    party: PartyParams,
    today: date,
) -> _Compared | None:
    offer = _find_offer(conn, offer_id)
    if offer is None:
        return None
    rows = _shown_departures(conn, offer, party, today)
    # Bez izabranog prvi u `rows`, a tu su aktivni termini ispred ostalih. Solver ne menja redosled.
    wanted = (row for row in rows if departure_id in (None, row["departure_id"]))
    row = next(wanted, None)
    selected_id = None if row is None else row["departure_id"]
    surcharges = (
        defaultdict(list) if selected_id is None else _surcharges(conn, offer_id, [selected_id])
    )
    return _Compared(offer, rows, _read_inputs(conn, rows, party), selected_id, surcharges)


def _compared_offer(
    compared: _Compared | None, party: PartyParams, display: Display, budget: _SolverBudget
) -> ComparedOfferOut | None:
    if compared is None:
        return None
    rows = _priced_for(compared.rows, compared.inputs, party, budget)
    if compared.selected_id is None:
        return ComparedOfferOut(
            **_summary_fields(compared.offer, rows), departure=None, surcharges=[]
        )
    row = _by_id(rows, compared.selected_id)
    surcharges = compared.surcharges
    return ComparedOfferOut(
        **_summary_fields(compared.offer, rows),
        departure=ComparedDepartureOut(**_departure_fields(row, party, display, surcharges)),
        surcharges=surcharges[None],
    )


def _by_id(rows: list[db.Row], departure_id: int) -> db.Row:
    return next(row for row in rows if row["departure_id"] == departure_id)


@contextmanager
def _snapshot() -> Iterator[psycopg.Connection[db.Row]]:
    """Termini i cene moraju da budu iz istog stanja i kad ingest upisuje između upita."""
    with db.public_transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        yield conn


def _find_offer(conn: psycopg.Connection[db.Row], offer_id: int) -> db.Row | None:
    args = {"offer_id": offer_id, "max_staleness_hours": settings.search_max_staleness_hours}
    return conn.execute(_OFFER, args).fetchone()


def _shown_departures(
    conn: psycopg.Connection[db.Row],
    offer: db.Row,
    party: PartyParams,
    today: date,
) -> list[db.Row]:
    """Termini ponude, još bez cene za sastav (`_priced_for`)."""
    rows = conn.execute(
        _DEPARTURES,
        {
            "offer_id": offer["id"],
            "adults": party.adults,
            "today": today,
            "expired_days": settings.expired_shown_days,
            "sold_out_days": settings.sold_out_shown_days,
            "is_current": offer["is_active"] and offer["is_fresh"],
        },
    ).fetchall()
    return with_surcharges(conn, rows)


def _read_inputs(
    conn: psycopg.Connection[db.Row], rows: list[db.Row], party: PartyParams
) -> _PriceInputs:
    """Čita sve za solver dok je transakcija otvorena; solver posle radi bez veze."""
    if not party.has_party:
        return _PriceInputs({}, {})
    options = price_options(conn, [row["departure_id"] for row in rows])
    return _PriceInputs(options, rates_for(conn, options, [row["surcharges"] for row in rows]))


def _priced_for(
    rows: list[db.Row],
    inputs: _PriceInputs,
    party: PartyParams,
    budget: _SolverBudget,
) -> list[db.Row]:
    """Za odrasle red već nosi cenu iz indeksa. Sa decom ili brojem soba cenu daje solver, za
    svaki termin, kao u pretrazi (search-v2.md, odeljak 4); termin bez rešenja ostaje bez cene.
    Termini sa istim cenama računaju se jednom, kao u pretrazi (`SolvedPrices`). Posle roka iz
    `budget` termin se ne računa i ostaje bez cene."""
    if not party.has_party:
        return rows
    solved: SolvedPrices = {}
    priced = []
    for row in rows:
        prices = inputs.options.get(row["departure_id"], [])
        found = None
        if time.monotonic() >= budget.deadline:
            budget.skipped = True
        else:
            found = party_price(
                inputs.rates,
                prices,
                row["child_age_on"],
                party,
                row["nights"],
                row["surcharges"],
                solved,
            )
        if found is None:
            priced.append({**row, "total_amount": None, "total_rsd": None})
            continue
        solution, price = found
        priced.append(
            {
                **row,
                **vars(price),
                "rooms_used": solution.room_count,
                "plan": plan(solution),
                "child_pricing": solution.child_pricing,
            }
        )
    return priced


def _surcharges(
    conn: psycopg.Connection[db.Row], offer_id: int, departure_ids: list[int]
) -> defaultdict[int | None, list[SurchargeOut]]:
    """Po terminu; pod `None` su doplate koje važe za sve termine."""
    surcharges: defaultdict[int | None, list[SurchargeOut]] = defaultdict(list)
    for row in conn.execute(
        """
        SELECT * FROM surcharge
        WHERE offer_id = %(offer_id)s
          AND (departure_id IS NULL OR departure_id = ANY(%(ids)s))
        ORDER BY kind, id
        """,
        {"offer_id": offer_id, "ids": departure_ids},
    ):
        surcharges[row["departure_id"]].append(_surcharge(row))
    return surcharges


def _summary_fields(offer: db.Row, rows: list[db.Row]) -> dict[str, Any]:
    """Polja iz `OfferSummaryOut`, osim doplata."""
    return {
        "offer_id": offer["id"],
        "title": offer["title"],
        "slug": offer["slug"],
        "url": offer["url"],
        "last_seen_at": offer["last_seen_at"],
        "state": _offer_state(offer, {row["state"] for row in rows}),
        "agency": AgencyOut(name=offer["agency_name"], slug=offer["agency_slug"]),
        "accommodation": accommodation_out(offer),
        "destination": destination_out({**offer, "country_code": offer["destination_country"]}),
    }


def _per_night(estimate: PriceOut | None, nights: int) -> Decimal | None:
    if estimate is None or nights <= 0:
        return None
    return (estimate.total_amount / nights).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _departure_fields(
    row: db.Row,
    party: PartyParams,
    display: Display,
    surcharges: defaultdict[int | None, list[SurchargeOut]],
) -> dict[str, Any]:
    return {
        **departure_out(row).model_dump(),
        "state": row["state"],
        "transport_included": row["transport_included"],
        "estimate": None if row["total_amount"] is None else _estimate(row, party, display),
        "surcharges": surcharges[row["departure_id"]],
    }


@dataclass
class _Others:
    """Termini istog smeštaja kod drugih agencija, pročitani pre solvera."""

    rows: list[db.Row]
    inputs: _PriceInputs


def _other_departures(
    conn: psycopg.Connection[db.Row],
    offer: db.Row,
    compared: db.Row,
    party: PartyParams,
    today: date,
) -> _Others:
    args: dict[str, Any] = {
        "accommodation_id": offer["accommodation_id"],
        "agency_id": offer["agency_id"],
        "start_date": compared["start_date"],
        "nights": compared["nights"],
        "adults": party.adults,
        "today": today,
        "max_staleness_hours": settings.search_max_staleness_hours,
    }
    if not party.has_party:
        nearest = with_surcharges(conn, conn.execute(_OTHER_AGENCIES, args).fetchall())
        return _Others(nearest, _PriceInputs({}, {}))
    found = conn.execute(f"SELECT {_OTHER_DEPARTURES}", args).fetchall()  # nosec B608  # konstanta
    rows = with_surcharges(conn, found)
    return _Others(rows, _read_inputs(conn, rows, party))


def _same_accommodation(
    compared: db.Row,
    others: _Others,
    party: PartyParams,
    display: Display,
    budget: _SolverBudget,
) -> SameAccommodationOut:
    return SameAccommodationOut(
        departure_id=compared["departure_id"],
        offers=[
            _other_offer(row, compared, party, display)
            for row in (
                _nearest_for_party(others, party, budget) if party.has_party else others.rows
            )
        ],
    )


def _nearest_for_party(others: _Others, party: PartyParams, budget: _SolverBudget) -> list[db.Row]:
    """Isti izbor i redosled kao `_OTHER_AGENCIES`, sa cenom iz solvera umesto iz indeksa."""

    def rank(row: db.Row) -> tuple[Any, ...]:
        price = row["total_rsd"]
        distance = (row["days_apart"], row["nights_apart"])
        return (price is None, *distance, price or 0, bool(row["surcharges_unknown"]))

    nearest: dict[int, db.Row] = {}
    for row in _priced_for(others.rows, others.inputs, party, budget):
        best = nearest.get(row["id"])
        if best is None or (*rank(row), row["departure_id"]) < (*rank(best), best["departure_id"]):
            nearest[row["id"]] = row
    return sorted(nearest.values(), key=lambda row: (*rank(row), row["id"]))


def _estimate(row: db.Row, party: PartyParams, display: Display) -> PriceOut:
    return price_out(
        row,
        party.adults,
        display,
        party.ages,
        row.get("child_pricing"),
        party.assumed_child_age,
    )


def _other_offer(
    row: db.Row, compared: db.Row, party: PartyParams, display: Display
) -> OtherOfferOut:
    price = None
    difference = None
    if row["total_amount"] is not None:
        price = BasePriceOut(
            **price_fields(
                row,
                party.adults,
                display,
                party.ages,
                row.get("child_pricing"),
                party.assumed_child_age,
            )
        )
        # Samo kad obe agencije pišu u istoj valuti, pa je razlika ista kao kod njih, i bez cene
        # koja više ne važi. Oduzimaju se prikazani iznosi, da se razlika slaže sa njima.
        if (
            compared["state"] == DepartureState.ACTIVE
            and compared["total_amount"] is not None
            and compared["currency"] == row["currency"]
        ):
            difference = price.total_amount - shown_total(compared, display)
    return OtherOfferOut(
        offer_id=row["id"],
        title=row["title"],
        slug=row["slug"],
        url=row["url"],
        last_seen_at=row["last_seen_at"],
        agency=AgencyOut(name=row["agency_name"], slug=row["agency_slug"]),
        departure=departure_out(row),
        transport_included=row["transport_included"],
        price=price,
        price_difference=difference,
    )


def _offer_state(offer: db.Row, states: set[DepartureState]) -> OfferState:
    if DepartureState.ACTIVE in states:
        return OfferState.ACTIVE
    if DepartureState.SOLD_OUT in states:
        return OfferState.SOLD_OUT
    if states:
        return OfferState.EXPIRED
    if offer["is_active"] and not offer["is_fresh"]:
        return OfferState.STALE
    return OfferState.GONE


def _room_price(row: db.Row) -> RoomPriceOut:
    return RoomPriceOut(**{name: row[name] for name in RoomPriceOut.model_fields})


def _surcharge(row: db.Row) -> SurchargeOut:
    return SurchargeOut(**{name: row[name] for name in SurchargeOut.model_fields})
