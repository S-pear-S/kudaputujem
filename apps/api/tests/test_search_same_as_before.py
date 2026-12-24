"""Uzak upit pretrage daje isto što i stari, nad istim slučajnim skupom (brzina-v1, odeljak 4).

Stari upit je ovde prepisan doslovno, kao merilo. Nosio je sve kolone kroz svaki korak i čitao
skup dva puta, jednom za zbir, jednom za stranu.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date
from typing import Any

import psycopg
import pytest

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

if DATABASE_URL:
    from travelapi.click.service import CLICKS
    from travelapi.pricing.display import display_for
    from travelapi.search import service
    from travelapi.search.models import SearchParams, SortBy

_TODAY = date(2097, 7, 1)

_OLD_SHOWN = f"""
    matching AS (
        SELECT o.id, o.title, o.slug, o.url, o.last_seen_at, o.accommodation_id, o.destination_id,
               a.id AS agency_id, a.name AS agency_name, a.slug AS agency_slug,
               d.id AS departure_id, d.start_date, d.end_date, d.nights,
               d.transport_type, COALESCE(d.board_type, o.board_type) AS board_type,
               d.departure_place_raw,
               NOT {service.WITHOUT_TRANSPORT} AS transport_included,
               i.total_rsd, {service.PRICE_COLUMNS}, i.surcharges_unknown, i.plan, st.state,
               bool_or(st.state = 'ACTIVE') OVER (PARTITION BY o.id) AS offer_is_active
        {service.FROM} {service.DEPARTURE_STATE} WHERE {{where}}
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


def _old_search(params: SearchParams) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from travelapi import db

    today = _TODAY
    with db.transaction() as conn:
        root = service._requested_destination(conn, params)
        display = display_for(conn, params.currency)
        where, args = service._filters(conn, params, today, root, display)
        shown = _OLD_SHOWN.format(where=where)

        counts = conn.execute(
            f"""
            WITH {shown}
            SELECT count(DISTINCT id) FILTER (WHERE offer_is_active) AS matching,
                   count(DISTINCT id) FILTER (
                       WHERE offer_is_active AND total_rsd IS NOT NULL
                   ) AS priced,
                   count(DISTINCT id) FILTER (
                       WHERE NOT offer_is_active AND total_rsd IS NOT NULL
                   ) AS unavailable,
                   count(DISTINCT agency_id) FILTER (WHERE total_rsd IS NOT NULL) AS agencies
            FROM shown
            """,
            args,
        ).fetchone()
        if counts is None:  # pragma: no cover — agregat bez GROUP BY uvek vraća jedan red
            raise RuntimeError("brojanje ponuda nije vratilo red")

        direction = params.sort_dir.sql
        # Ponudu predstavlja najjeftiniji termin, a kod sortiranja po datumu prvi po redu.
        shown_first = f"start_date {direction}, " if params.sort_by is SortBy.DATE else ""
        rows = conn.execute(
            f"""
            WITH {shown}, chosen AS (
                SELECT DISTINCT ON (id)
                       *, count(*) OVER (PARTITION BY id) AS matching_departures
                FROM shown WHERE total_rsd IS NOT NULL
                ORDER BY id, {shown_first}total_rsd, start_date, departure_id
            ), page AS (
                SELECT * FROM chosen
                ORDER BY offer_is_active DESC, {params.sort_by.sql} {direction} NULLS LAST, id
                LIMIT %(limit)s OFFSET %(offset)s
            )
            SELECT page.*,
                   acc.name AS accommodation_name, acc.stars,
                   dest.name_sr AS destination_name, dest.slug AS destination_slug,
                   dest.country_code,
                   {CLICKS.format(offer="page.id")}
            FROM page
            LEFT JOIN accommodation acc ON acc.id = page.accommodation_id
            LEFT JOIN destination dest ON dest.id = page.destination_id
            ORDER BY offer_is_active DESC, {params.sort_by.sql} {direction} NULLS LAST, page.id
            """,
            {
                **args,
                "limit": params.page_size,
                "offset": (params.page - 1) * params.page_size,
            },
        ).fetchall()
        return counts, service.with_surcharges(conn, rows)


# Malo hotela, datuma i iznosa, da se često sretnu isti hotel sa prevozom i bez njega, i iste cene.
# Oko petine termina nema cenu, a deo je popunjen, nestao ili prošao.
_RANDOM_SET = """
    SELECT setseed(0.42);

    INSERT INTO accommodation (destination_id, slug, name, stars)
    SELECT id, 'proba-' || id, 'Vila Proba ' || id, 3
    FROM destination WHERE kind = 'RESORT' AND country_code IN ('GR', 'ME') ORDER BY id LIMIT 12;

    CREATE TEMP TABLE hotel ON COMMIT DROP AS
    SELECT row_number() OVER (ORDER BY id) AS n, id, destination_id
    FROM accommodation WHERE slug LIKE 'proba-%';

    INSERT INTO offer (source_id, agency_id, external_id, product_kind, title, slug, url,
                       accommodation_id, destination_id, transport_type, board_type,
                       content_hash, is_active, last_seen_at)
    SELECT s.id, s.agency_id, 'isto-' || r.n,
           CASE WHEN r.n % 25 = 0 THEN 'TRANSPORT' ELSE 'PACKAGE' END,
           'Ponuda ' || r.n, 'ponuda-' || r.n, 'https://primer.rs/' || r.n,
           CASE WHEN r.n % 10 <> 0 THEN h.id END, h.destination_id,
           (ARRAY['BUS', 'OWN', 'PLANE', 'OWN'])[1 + floor(r.b * 4)::int],
           (ARRAY['BB', 'HB', 'AI'])[1 + r.n % 3], md5(r.n::text), r.n % 11 <> 3,
           now() - make_interval(hours => r.n % 7 * 20)
    FROM (SELECT n, random() AS a, random() AS b, random() AS c
          FROM generate_series(1, 400) n) r
    JOIN (SELECT id, agency_id, row_number() OVER (ORDER BY id) - 1 AS k, count(*) OVER () AS total
          FROM source WHERE is_enabled) s ON s.k = floor(r.a * s.total)
    JOIN hotel h ON h.n = 1 + floor(r.c * 12);

    INSERT INTO departure (offer_id, start_date, end_date, nights, transport_type, board_type,
                           gone_at, sold_out_at)
    SELECT id, start_date, start_date + nights, nights, transport_type,
           CASE WHEN c < 0.2 THEN 'FB' END,
           CASE WHEN b > 0.8 THEN now() - make_interval(days => (c * 12)::int) END,
           CASE WHEN c >= 0.9 THEN now() - make_interval(days => (b * 40)::int) END
    FROM (
        SELECT DISTINCT ON (o.id, k) o.id, o.transport_type, random() AS b, random() AS c,
               DATE '2097-06-20' + k * 7 AS start_date, (ARRAY[7, 10])[1 + o.id % 2] AS nights
        FROM offer o, generate_series(0, 5) k WHERE o.external_id LIKE 'isto-%'
    ) d;

    INSERT INTO departure_price_index (departure_id, offer_id, pax, rooms_used, total_amount,
                                       total_rsd, per_person_rsd, currency, fx_rate, fx_source)
    SELECT id, offer_id, pax, 1, amount * pax, amount * pax * 117.2, amount * 117.2, 'EUR', 117.2,
           'FALLBACK'
    FROM (
        SELECT d.id, d.offer_id, 100 + 50 * floor(random() * 5) AS amount, random() AS r
        FROM departure d JOIN offer o ON o.id = d.offer_id WHERE o.external_id LIKE 'isto-%'
    ) d, generate_series(1, 2) pax
    WHERE r > 0.2;
"""

_PARAMS: list[dict[str, Any]] = [
    {"sortBy": sort, "sortDir": direction, "transportMode": mode, **filters}
    for sort in ("PRICE", "DATE", "NIGHTS", "UPDATED")
    for direction in ("ASC", "DESC")
    for mode in ("AGENCY", "OWN")
    for filters in (
        {"pageSize": 100},
        {"pageSize": 7, "page": 3},
        {"pageSize": 100, "page": 50},
        {"destinationSlug": "grcka", "pageSize": 50, "adults": 1},
        {"dateFrom": "2097-07-04", "dateTo": "2097-07-12", "nightsMin": 8},
        {"priceMin": "250", "priceMax": "500", "transportType": "BUS"},
        {"boardType": "FB", "page": 2, "pageSize": 5},
        {"dateTo": "2097-06-30", "pageSize": 100},
        {"adults": 8},
    )
]


@pytest.mark.database_owner  # skup se pravi preko privremene tabele
def test_uzak_upit_daje_isto_sto_i_stari() -> None:
    from travelapi import db

    with db.transaction() as conn:
        conn.execute(_RANDOM_SET)

    listed = unavailable = several = 0
    for raw in _PARAMS:
        params = SearchParams.model_validate(raw)
        counts, rows = _old_search(params)
        new = service.search(params, _TODAY)
        assert (
            new.total, new.unpriced_offers, new.unavailable_offers, new.agency_count
        ) == (
            counts["priced"],
            counts["matching"] - counts["priced"],
            counts["unavailable"],
            counts["agencies"],
        ), raw
        # Opcije prevoza ne dolaze iz ovog upita, pa se uporede samo polja reda.
        with db.transaction() as conn:
            display = display_for(conn, params.currency)
        old = [service._card(row, params, display, card.transport_options)
               for row, card in zip(rows, new.data, strict=True)]
        assert new.data == old, raw
        listed += len(rows)
        unavailable += sum(row["state"] != "ACTIVE" for row in rows)
        several += sum(row["matching_departures"] > 1 for row in rows)
    # Skup zaista pokriva ono što se poredi.
    assert min(listed, unavailable, several) > 300


# Cena koju solver daje ista je kao u indeksu iz `_RANDOM_SET`: soba za jednog po iznosu za jednog,
# a broj takvih soba je broj odraslih.
_PRICES = """
    INSERT INTO price_option (departure_id, offer_id, room_code, capacity_adults, capacity_total,
                              amount)
    SELECT i.departure_id, i.offer_id, 'jednokrevetna', 1, 1, i.total_amount
    FROM departure_price_index i JOIN offer o ON o.id = i.offer_id
    WHERE o.external_id LIKE 'isto-%' AND i.pax = 1;

    UPDATE departure_price_index i
    SET rooms_used = i.pax, plan = jsonb_build_array(
        jsonb_build_object('room_code', 'jednokrevetna', 'room_name', NULL, 'count', i.pax)
    )
    FROM offer o WHERE o.id = i.offer_id AND o.external_id LIKE 'isto-%';
"""


# Svaka jedinica, tri valute od kojih je jedna bez kursa, i doplate bez iznosa, na ponudi i na
# terminu. Oko pola ponuda nema nijednu.
_SURCHARGES = """
    INSERT INTO surcharge (offer_id, departure_id, code, name, kind, unit, amount, currency,
                           payable)
    SELECT o.id, CASE WHEN random() < 0.3 THEN d.id END,
           (ARRAY['TOURIST_TAX', 'FUEL', 'OTHER'])[1 + floor(random() * 3)::int], 'Doplata ' || n,
           CASE WHEN random() < 0.8 THEN 'MANDATORY' ELSE 'OPTIONAL' END,
           (ARRAY['PER_PERSON', 'PER_PERSON_PER_NIGHT', 'PER_UNIT', 'PER_UNIT_PER_NIGHT',
                  'PER_BOOKING'])[1 + floor(random() * 5)::int],
           CASE WHEN random() < 0.9 THEN 1 + floor(random() * 3) END,
           (ARRAY['EUR', 'EUR', 'USD', 'TND'])[1 + floor(random() * 4)::int],
           (ARRAY['IN_ADVANCE', 'ON_SITE', 'NOT_STATED'])[1 + floor(random() * 3)::int]
    FROM offer o
    CROSS JOIN generate_series(1, 2) n
    CROSS JOIN LATERAL (SELECT id FROM departure WHERE offer_id = o.id ORDER BY id LIMIT 1) d
    WHERE o.external_id LIKE 'isto-%' AND o.id % 2 = 0;
"""


@pytest.fixture
def usd_rate() -> Iterator[None]:
    with psycopg.connect(DATABASE_URL or "") as conn:
        conn.execute(
            "INSERT INTO exchange_rate (rate_date, currency, rate_rsd)"
            " VALUES ('2026-12-18', 'USD', 100.123456)"
        )
    yield
    with psycopg.connect(DATABASE_URL or "") as conn:
        conn.execute("DELETE FROM exchange_rate")


def _add_surcharges() -> None:
    from travelapi import db
    from travelapi.pricing.price_index import rebuild_offer

    with db.transaction() as conn:
        conn.execute(_SURCHARGES)
        for row in conn.execute("SELECT id FROM offer WHERE external_id LIKE 'isto-%'").fetchall():
            rebuild_offer(conn, row["id"])
        found = conn.execute(
            """
            SELECT count(*) FILTER (WHERE surcharge_amount > 0) AS same,
                   count(*) FILTER (WHERE surcharge_other_rsd > 0) AS other,
                   count(*) FILTER (WHERE surcharges_unknown) AS unknown
            FROM departure_price_index
            """
        ).fetchone()
    assert found is not None and min(found.values()) > 50, found


@pytest.mark.database_owner
@pytest.mark.usefixtures("usd_rate")
@pytest.mark.parametrize("with_surcharges", [False, True], ids=["bez-doplata", "sa-doplatama"])
def test_put_sa_solverom_daje_isto_sto_i_indeks(
    monkeypatch: pytest.MonkeyPatch, with_surcharges: bool
) -> None:
    """Pretraga sa decom prepisuje korake SQL-a u Python-u (search-v2.md, odeljak 4). Za odrasle
    oba puta moraju da daju isti odgovor: isti zbir, iste ponude, termine, cene i redosled."""
    from travelapi import db

    with db.transaction() as conn:
        conn.execute(_RANDOM_SET)
        conn.execute(_PRICES)
    if with_surcharges:
        _add_surcharges()

    compared = 0
    for raw in _PARAMS:
        params = SearchParams.model_validate(raw)
        expected = service.search(params, _TODAY)
        with monkeypatch.context() as patch:
            patch.setattr(SearchParams, "has_party", property(lambda _: True))
            found = service.search(params, _TODAY)
        if params.adults == 8:
            # Indeks nema cenu za 8, a prevoz sa decom računa sedište za jednog puta broj putnika.
            for response in (expected, found):
                for card in response.data:
                    for option in card.transport_options:
                        option.price = None
        assert found == expected, raw
        compared += len(found.data)
    assert compared > 500
