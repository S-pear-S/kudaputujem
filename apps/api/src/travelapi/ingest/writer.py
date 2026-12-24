"""Upisuje jednu ponudu sa svim terminima i cenama.

## Termini se uparuju, ne brišu

Termin se prepoznaje po datumima i mestu polaska (jedinstveni indeks u bazi). Menja se samo
ono što je drugačije: termin sa istim podacima zadržava svoj red, cene, doplate i prevoz.
Termin koji više nije na sajtu dobija `gone_at` i ostaje u bazi sa poslednjom cenom, a kad se
vrati, isti red ponovo važi (`docs/design/funkcije-v1.md`, 1.1). Pretraga takve ne vraća.

Cene, doplate i prevoz nemaju stabilan identitet na sajtu agencije: "1/2 349" sutra je
"1/2 359". Zato se za termin na kom se bilo šta od toga promenilo cela ta lista zameni.

Istorija cena i doplata se zato vodi posebno, u `price_history` i `surcharge_history`, i upisuje
u istoj transakciji.

## Zašto nema `offer.validate()` poziva

`OfferIn`/`DepartureIn` (pydantic, `travelcore.models`) i pravila koja zavise od VIŠE polja
(datum povratka pre datuma polaska, aranžman bez termina/smeštaja) imaju kao
`@model_validator`, koji se pokreće automatski PRI KONSTRUKCIJI — dakle i pri parsiranju
HTTP tela u FastAPI-ju.
Do trenutka kad `write()` dobije `offer: OfferIn`, ta pravila su već zagarantovano
zadovoljena; drugi poziv bi bio mrtav kod, ne dodatna sigurnost.

## Transakcija po ponudi

`write()` otvara SVOJU `db.transaction()` — jedan poziv ove funkcije je jedna transakcija
(§9, `pool.connection()` je već tačno jedna transakcija). Poziva iz `ingest/service.py`
hvata izuzetak po ponudi, pa jedna loša ponuda rollback-uje samo svoju transakciju;
prethodno komitovane ponude u istom batch-u ostaju upisane.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass
from datetime import date
from enum import Enum, auto
from typing import Any, LiteralString

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from travelcore.enums import ChildAgeUpper, PriceSlot
from travelcore.models import DepartureIn, OfferIn, PriceIn, SurchargeIn, TransportLegIn
from travelcore.normalize.text import slugify

from .. import db
from ..accommodation.resolver import resolve_or_create as resolve_accommodation
from ..geo.resolver import Resolution, resolve_departure_hub
from ..geo.resolver import resolve as resolve_destination
from ..pricing.price_index import rebuild_offer
from . import price_history, surcharge_history


class Outcome(Enum):
    CREATED = auto()
    UPDATED = auto()
    UNCHANGED = auto()


@dataclass(frozen=True)
class WriteResult:
    offer_id: int
    outcome: Outcome
    #: Ponuda bez mesta ne izlazi u pretrazi po mestu.
    has_place: bool


def write(offer: OfferIn, source_id: int, agency_id: int) -> WriteResult:
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT id, content_hash, accommodation_id, destination_id FROM offer "
            "WHERE source_id = %(source_id)s AND external_id = %(external_id)s",
            {"source_id": source_id, "external_id": offer.external_id},
        ).fetchone()

        destination = resolve_destination(conn, offer.destination_raw, source_id=source_id)
        accommodation_id: int | None = None
        if offer.accommodation is not None:
            accommodation_id = resolve_accommodation(
                conn,
                offer.accommodation,
                destination.destination_id,
                source_id,
                current_id=existing["accommodation_id"] if existing is not None else None,
            )

        upper = _child_age_upper(conn, source_id)
        content_hash = _content_hash(offer, upper)
        has_place = destination.destination_id is not None or (
            existing is not None and existing["destination_id"] is not None
        )
        # Mesto koje je u međuvremenu prepoznato mora da se upiše i kad se ponuda nije menjala.
        place_found = (
            existing is not None
            and existing["destination_id"] is None
            and destination.destination_id is not None
        )
        if (
            existing is not None
            and existing["content_hash"] == content_hash
            and not place_found
        ):
            offer_id: int = existing["id"]
            _touch(conn, offer_id, offer)
            _record_history(conn, offer_id)  # termin koji se vratio
            return WriteResult(offer_id, Outcome.UNCHANGED, has_place)

        offer_id = _upsert_offer(
            conn, offer, source_id, agency_id, destination, accommodation_id, content_hash
        )
        _sync_children(conn, offer_id, offer, upper)
        _refresh_denormalized_columns(conn, offer_id)
        _record_history(conn, offer_id)
        rebuild_offer(conn, offer_id)

    outcome = Outcome.CREATED if existing is None else Outcome.UPDATED
    return WriteResult(offer_id, outcome, has_place)


def _record_history(conn: psycopg.Connection[db.Row], offer_id: int) -> None:
    price_history.record(conn, offer_id)
    surcharge_history.record(conn, offer_id)


def _child_age_upper(conn: psycopg.Connection[db.Row], source_id: int) -> ChildAgeUpper:
    row = conn.execute(
        "SELECT child_age_upper FROM source WHERE id = %(id)s", {"id": source_id}
    ).fetchone()
    if row is None:
        raise ValueError(f"nema izvora {source_id}")
    return ChildAgeUpper(row["child_age_upper"])


def _content_hash(offer: OfferIn, upper: ChildAgeUpper) -> str:
    """Otisak ponude. Kad cena nosi napisanu granicu uzrasta, u otisak ulazi i pravilo izvora,
    pa se posle promene pravila ponuda upiše ponovo i bez promene na sajtu."""
    content_hash = offer.content_hash()
    written = any(
        p.child_age_to_written is not None for d in offer.departures for p in d.prices
    )
    if not written:
        return content_hash
    return hashlib.sha256(f"{content_hash}:{upper.value}".encode()).hexdigest()


def child_age_to(price: PriceIn, upper: ChildAgeUpper) -> int | None:
    """Najveći uzrast deteta po pravilu izvora (ADR 0006 tačka 32): "do 12" je 11, osim kad
    izvor izričito kaže da je 12 još dete."""
    if price.child_age_to_written is None:
        return price.child_age_to
    if upper is ChildAgeUpper.INCLUSIVE:
        return price.child_age_to_written
    return price.child_age_to_written - 1


# ------------------------------------------------------------------ ponuda


def _upsert_offer(
    conn: psycopg.Connection[db.Row],
    offer: OfferIn,
    source_id: int,
    agency_id: int,
    destination: Resolution,
    accommodation_id: int | None,
    content_hash: str,
) -> int:
    row = conn.execute(
        """
        INSERT INTO offer (
            source_id, agency_id, external_id, product_kind, title, slug, url,
            accommodation_id, destination_id, destination_raw, country_code,
            transport_type, board_type,
            description, images, highlights, included, not_included, raw_attributes,
            currency, content_hash, is_active, last_seen_at, last_changed_at
        ) VALUES (
            %(source_id)s, %(agency_id)s, %(external_id)s, %(product_kind)s, %(title)s,
            %(slug)s, %(url)s, %(accommodation_id)s, %(destination_id)s,
            %(destination_raw)s, %(country_code)s,
            %(transport_type)s, %(board_type)s, %(description)s, %(images)s, %(highlights)s,
            %(included)s, %(not_included)s, %(raw_attributes)s, %(currency)s,
            %(content_hash)s, TRUE, now(), now()
        )
        ON CONFLICT (source_id, external_id) DO UPDATE SET
            product_kind = EXCLUDED.product_kind,
            title = EXCLUDED.title,
            slug = EXCLUDED.slug,
            url = EXCLUDED.url,
            accommodation_id = COALESCE(EXCLUDED.accommodation_id, offer.accommodation_id),
            destination_id = COALESCE(EXCLUDED.destination_id, offer.destination_id),
            destination_raw = EXCLUDED.destination_raw,
            country_code = COALESCE(EXCLUDED.country_code, offer.country_code),
            transport_type = EXCLUDED.transport_type,
            board_type = EXCLUDED.board_type,
            description = EXCLUDED.description,
            images = EXCLUDED.images,
            highlights = EXCLUDED.highlights,
            included = EXCLUDED.included,
            not_included = EXCLUDED.not_included,
            raw_attributes = EXCLUDED.raw_attributes,
            currency = EXCLUDED.currency,
            content_hash = EXCLUDED.content_hash,
            is_active = TRUE,
            last_seen_at = now(),
            last_changed_at = now(),
            updated_at = now()
        RETURNING id
        """,
        {
            "source_id": source_id,
            "agency_id": agency_id,
            "external_id": offer.external_id,
            "product_kind": offer.product_kind.value,
            "title": offer.title,
            "slug": slugify(offer.title),
            "url": offer.url,
            "accommodation_id": accommodation_id,
            "destination_id": destination.destination_id,
            "destination_raw": offer.destination_raw,
            "country_code": destination.country_code,
            "transport_type": offer.transport_type.value,
            "board_type": offer.board_type.value,
            "description": offer.description,
            "images": Jsonb(offer.images),
            "highlights": Jsonb(offer.highlights),
            "included": Jsonb(offer.included),
            "not_included": Jsonb(offer.not_included),
            "raw_attributes": Jsonb(offer.raw_attributes),
            "currency": offer.currency,
            "content_hash": content_hash,
        },
    ).fetchone()
    if row is None:  # pragma: no cover — INSERT ... ON CONFLICT ... RETURNING uvek vraća red
        raise RuntimeError("upsert offer nije vratio red")
    upserted_id: int = row["id"]
    return upserted_id


def _touch(conn: psycopg.Connection[db.Row], offer_id: int, offer: OfferIn) -> None:
    conn.execute(
        "UPDATE offer SET last_seen_at = now(), is_active = TRUE,"
        " destination_raw = %(destination_raw)s WHERE id = %(id)s",
        {"id": offer_id, "destination_raw": offer.destination_raw},
    )
    _mark_seen(conn, offer_id, offer)


# ------------------------------------------------------------------ termini i cene


_Values = dict[str, Any]
_DepartureKey = tuple[date, date, str]


def _key(start: date, end: date, place: str | None) -> _DepartureKey:
    """Isti ključ kao `uq_departure_natural` u bazi."""
    return (start, end, place or "")


def _departure_keys(offer: OfferIn) -> list[_DepartureKey]:
    return [_key(d.start_date, d.end_date, d.departure_place_raw) for d in offer.departures]


def _sync_children(
    conn: psycopg.Connection[db.Row], offer_id: int, offer: OfferIn, upper: ChildAgeUpper
) -> None:
    repeated = [key for key, count in Counter(_departure_keys(offer)).items() if count > 1]
    if repeated:
        start, end, place = repeated[0]
        # Bez ovoga bi drugi termin tiho zamenio cene prvog.
        raise ValueError(f"isti termin dva puta: {start} do {end}, polazak {place or 'nepoznat'}")

    _sync_rows(
        conn,
        "surcharge",
        offer_id,
        None,
        [_surcharge_values(surcharge, offer.currency) for surcharge in offer.surcharges],
    )

    existing = {
        _key(row["start_date"], row["end_date"], row["departure_place_raw"]): row
        for row in conn.execute(
            "SELECT * FROM departure WHERE offer_id = %(offer_id)s", {"offer_id": offer_id}
        )
    }
    for key, departure in zip(_departure_keys(offer), offer.departures, strict=True):
        departure_id = _write_departure(
            conn,
            offer_id,
            existing.get(key),
            _departure_values(conn, departure, offer),
            available=departure.is_available,
        )
        _sync_rows(
            conn,
            "price_option",
            offer_id,
            departure_id,
            [_price_values(price, offer.currency, upper) for price in departure.prices],
        )
        _sync_rows(
            conn,
            "surcharge",
            offer_id,
            departure_id,
            [_surcharge_values(surcharge, offer.currency) for surcharge in departure.surcharges],
        )
        _sync_rows(
            conn,
            "transport_leg",
            offer_id,
            departure_id,
            [_leg_values(leg) for leg in departure.legs],
        )

    seen = _mark_seen(conn, offer_id, offer)
    conn.execute(
        """
        UPDATE departure SET gone_at = now(), updated_at = now()
        WHERE offer_id = %(offer_id)s AND gone_at IS NULL AND id <> ALL(%(seen)s::bigint[])
        """,
        {"offer_id": offer_id, "seen": seen},
    )


def _mark_seen(conn: psycopg.Connection[db.Row], offer_id: int, offer: OfferIn) -> list[int]:
    """Termini koji su sada na sajtu: viđeni su, i nisu nestali ako su ranije bili."""
    keys = _departure_keys(offer)
    rows = conn.execute(
        """
        UPDATE departure d SET last_seen_at = now(), gone_at = NULL
        FROM unnest(%(starts)s::date[], %(ends)s::date[], %(places)s::text[])
             AS s (start_date, end_date, place)
        WHERE d.offer_id = %(offer_id)s AND d.start_date = s.start_date
          AND d.end_date = s.end_date AND COALESCE(d.departure_place_raw, '') = s.place
        RETURNING d.id
        """,
        {
            "offer_id": offer_id,
            "starts": [key[0] for key in keys],
            "ends": [key[1] for key in keys],
            "places": [key[2] for key in keys],
        },
    ).fetchall()
    return [row["id"] for row in rows]


def _write_departure(
    conn: psycopg.Connection[db.Row],
    offer_id: int,
    existing: db.Row | None,
    values: _Values,
    *,
    available: bool,
) -> int:
    """Popunjenost iz adaptera (`is_available`) se vodi samo kroz `sold_out_at`."""
    if existing is None:
        row = conn.execute(
            _INSERT_DEPARTURE.format(
                columns=_names(values),
                values=sql.SQL(", ").join(map(sql.Placeholder, values)),
            ),
            {**values, "offer_id": offer_id, "available": available},
        ).fetchone()
        if row is None:  # pragma: no cover — INSERT ... RETURNING uvek vraća red
            raise RuntimeError("insert departure nije vratio red")
        inserted_id: int = row["id"]
        return inserted_id

    departure_id: int = existing["id"]
    changed = any(existing[column] != value for column, value in values.items())
    if changed or (existing["sold_out_at"] is None) != available:
        conn.execute(
            _UPDATE_DEPARTURE.format(
                assignments=sql.SQL(", ").join(
                    sql.SQL("{} = {}").format(sql.Identifier(column), sql.Placeholder(column))
                    for column in values
                )
            ),
            {**values, "id": departure_id, "available": available},
        )
    return departure_id


# `sold_out_at` pamti prvi trenutak kad je termin popunjen, i briše se kad ponovo ima mesta.
_INSERT_DEPARTURE = sql.SQL("""
    INSERT INTO departure (offer_id, {columns}, sold_out_at)
    VALUES (%(offer_id)s, {values}, CASE WHEN %(available)s THEN NULL ELSE now() END)
    RETURNING id
""")
_UPDATE_DEPARTURE = sql.SQL("""
    UPDATE departure SET
        {assignments}, updated_at = now(),
        sold_out_at = CASE WHEN %(available)s THEN NULL ELSE COALESCE(sold_out_at, now()) END
    WHERE id = %(id)s
""")


def _names(values: _Values) -> sql.Composed:
    return sql.SQL(", ").join(map(sql.Identifier, values))


def _sync_rows(
    conn: psycopg.Connection[db.Row],
    table: LiteralString,
    offer_id: int,
    departure_id: int | None,
    rows: list[_Values],
) -> None:
    """Zamenjuje redove jednog termina (ili cele ponude, kad je `departure_id` prazan), ali samo
    ako se razlikuju od onih u bazi."""
    owner = {"offer_id": offer_id, "departure_id": departure_id}
    mine = sql.SQL(
        "offer_id = %(offer_id)s AND departure_id IS NOT DISTINCT FROM %(departure_id)s::bigint"
    )
    current = conn.execute(
        sql.SQL("SELECT * FROM {} WHERE {}").format(sql.Identifier(table), mine), owner
    ).fetchall()
    if rows:
        columns = list(rows[0])
        before = Counter(tuple(row[column] for column in columns) for row in current)
        if before == Counter(tuple(row.values()) for row in rows):
            return
    elif not current:
        return

    conn.execute(sql.SQL("DELETE FROM {} WHERE {}").format(sql.Identifier(table), mine), owner)
    for row in rows:
        conn.execute(
            sql.SQL(
                "INSERT INTO {} (offer_id, departure_id, {}) "
                "VALUES (%(offer_id)s, %(departure_id)s, {})"
            ).format(
                sql.Identifier(table),
                _names(row),
                sql.SQL(", ").join(map(sql.Placeholder, row)),
            ),
            {**row, **owner},
        )


def _departure_values(
    conn: psycopg.Connection[db.Row], departure: DepartureIn, offer: OfferIn
) -> _Values:
    return {
        "external_id": departure.external_id,
        "start_date": departure.start_date,
        "end_date": departure.end_date,
        "nights": departure.nights,
        "days": departure.days,
        "transport_type": departure.transport_type.value,
        "departure_place_id": resolve_departure_hub(conn, departure.departure_place_raw),
        "departure_place_raw": departure.departure_place_raw,
        "board_type": (departure.board_type or offer.board_type).value,
        "seats_left": departure.seats_left,
        "is_last_minute": departure.is_last_minute,
        "min_price": min(
            (p.amount for p in departure.prices if p.slot in (PriceSlot.ADULT, PriceSlot.UNIT)),
            default=None,
        ),
        "currency": offer.currency,
    }


def _price_values(price: PriceIn, fallback_currency: str, upper: ChildAgeUpper) -> _Values:
    return {
        "room_code": price.room_code,
        "room_name": price.room_name,
        "capacity_adults": price.capacity_adults,
        "capacity_extra": price.capacity_extra,
        "capacity_total": price.capacity_total,
        "min_paying": price.min_paying,
        "slot": price.slot.value,
        "pricing_basis": price.pricing_basis.value,
        "board_type": price.board_type.value if price.board_type else None,
        "child_age_from": price.child_age_from,
        "child_age_to": child_age_to(price, upper),
        "amount": price.amount,
        "currency": price.currency or fallback_currency,
        "original_amount": price.original_amount,
        "discount_label": price.discount_label,
        "is_promo": price.is_promo,
        "min_stay_nights": price.min_stay_nights,
        "notes": price.notes,
    }


def _surcharge_values(surcharge: SurchargeIn, fallback_currency: str) -> _Values:
    return {
        "code": surcharge.code.value,
        "name": surcharge.name,
        "kind": surcharge.kind.value,
        "unit": surcharge.unit.value,
        "amount": surcharge.amount,
        "currency": surcharge.currency or fallback_currency,
        "payable": surcharge.payable.value,
        "raw_text": surcharge.raw_text,
    }


def _leg_values(leg: TransportLegIn) -> _Values:
    return {
        "leg_index": leg.leg_index,
        "direction": leg.direction,
        "mode": leg.mode.value,
        "carrier_name": leg.carrier_name,
        "carrier_code": leg.carrier_code,
        "vehicle_number": leg.vehicle_number,
        "from_place_raw": leg.from_place_raw,
        "from_terminal": leg.from_terminal,
        "to_place_raw": leg.to_place_raw,
        "to_terminal": leg.to_terminal,
        "depart_at": leg.depart_at,
        "arrive_at": leg.arrive_at,
        "depart_local": leg.depart_local,
        "arrive_local": leg.arrive_local,
        "duration_minutes": leg.duration_minutes,
        "stops": leg.stops,
    }


def _refresh_denormalized_columns(conn: psycopg.Connection[db.Row], offer_id: int) -> None:
    """Denormalizovane kolone na `offer` koje pretraga koristi za brzo filtriranje."""
    conn.execute(
        """
        UPDATE offer o SET
            min_nights = agg.min_nights,
            max_nights = agg.max_nights,
            first_departure = agg.first_departure,
            last_departure = agg.last_departure,
            departure_count = agg.departure_count
        FROM (
            SELECT
                MIN(nights) AS min_nights,
                MAX(nights) AS max_nights,
                MIN(start_date) AS first_departure,
                MAX(start_date) AS last_departure,
                COUNT(*) AS departure_count
            FROM departure WHERE offer_id = %(offer_id)s AND gone_at IS NULL
        ) agg
        WHERE o.id = %(offer_id)s
        """,
        {"offer_id": offer_id},
    )
