"""Puni bazu za merenje brzine velikim izmišljenim skupom (docs/design/brzina-v1.md).

    python apps/api/scripts/load_seed.py 100     # broj izvora

Skup prati pretpostavke iz docs/design/osvezavanje-v1.md: 350 ponuda po izvoru, 12 termina po
ponudi i 3 cene po terminu. Uz to svaki termin ima sobu 1/2+2 sa cenom za odraslog, dve dečje
cene po uzrastu i bebinu, kao u cenovnicima agencija, da pretraga sa decom ima šta da računa.
Cene za odrasle idu pravo u indeks, bez solvera: meri se čitanje, a upis je izmeren u
osvezavanje-v1.md. Isti broj izvora daje isti skup, osim dana od kog teku termini.

Radi samo nad `postgres-load` (port 5436); svaku drugu bazu odbija pre povezivanja. Pre punjenja
briše sve ponude u njoj.
"""

from __future__ import annotations

import os
import sys
import time

import psycopg

from travelapi.config import is_local_database

OFFERS_PER_SOURCE = 350

_STEPS: list[tuple[str, str]] = [
    (
        "praznjenje",
        """
        TRUNCATE offer, accommodation CASCADE;
        DELETE FROM agency WHERE slug LIKE 'load-%';
        SELECT setseed(0.42);
        """,
    ),
    (
        "izvori",
        """
        INSERT INTO agency (slug, name, website_url, product_kinds)
        SELECT 'load-' || n, 'Agencija ' || n, 'https://example.com', ARRAY['PACKAGE']
        FROM generate_series(1, {sources}) n;

        INSERT INTO source (agency_id, slug, label, base_url, adapter_key, product_kind,
                            acquisition_mode, tos_verdict, tos_checked_at,
                            child_age_verdict, child_age_checked_at, expected_min_items,
                            is_enabled)
        SELECT id, slug, name, website_url, 'load', 'PACKAGE', 'FEED', 'ALLOW', now(),
               'NOT_STATED', now(), 1, TRUE
        FROM agency WHERE slug LIKE 'load-%' ORDER BY id;
        """,
    ),
    (
        # Mesta nisu jednako tražena: prvo na spisku nosi najviše, svako sledeće manje.
        # Grčka je triput češća od ostalih zemalja.
        "smestaj",
        """
        CREATE TEMP TABLE place AS
        SELECT id, country_code,
               sum(weight) OVER (ORDER BY id) - weight AS low,
               sum(weight) OVER (ORDER BY id) AS high
        FROM (
            SELECT id, country_code,
                   (CASE WHEN country_code = 'GR' THEN 3.0 ELSE 1.0 END)
                   / row_number() OVER (PARTITION BY country_code ORDER BY id) AS weight
            FROM destination WHERE kind IN ('RESORT', 'ISLAND', 'CITY') AND country_code <> 'RS'
        ) w;

        INSERT INTO accommodation (destination_id, slug, name, stars)
        SELECT p.id, 'load-hotel-' || r.n,
               'Hotel ' || (ARRAY['Plava', 'Bela', 'Nova', 'Zlatna', 'Mala', 'Grand', 'Royal',
                                  'Sunny', 'Porto', 'Villa', 'Blue', 'Golden'])[1 + r.n % 12]
               || ' ' || (ARRAY['Laguna', 'Marina', 'Plaza', 'Palace', 'Stena', 'Zora', 'Beach',
                                'Garden', 'Elena', 'Panorama', 'Sirena'])[1 + r.n % 11]
               || ' ' || r.n,
               2 + r.n % 4
        FROM (SELECT n, random() * (SELECT max(high) FROM place) AS pick
              FROM generate_series(1, {offers} * 2 / 5) n) r
        JOIN place p ON r.pick >= p.low AND r.pick < p.high
        ORDER BY r.n;

        INSERT INTO accommodation_alias (accommodation_id, destination_id, raw_name, normalized)
        SELECT id, destination_id, name, regexp_replace(norm_text(name), 'hotel |villa ', '', 'g')
        FROM accommodation;
        """,
    ),
    (
        # Dve uzastopne ponude su par iste agencije. U trećini parova je isti hotel, jednom sa
        # prevozom i jednom bez njega. Svaka trideseta ponuda je sam prevoz, svaka deseta ugašena.
        "ponude",
        """
        CREATE TEMP TABLE hotel AS
        SELECT row_number() OVER (ORDER BY id) AS n, id, destination_id FROM accommodation;
        CREATE UNIQUE INDEX ON hotel (n);
        ANALYZE hotel;

        INSERT INTO offer (source_id, agency_id, external_id, product_kind, title, slug, url,
                           accommodation_id, destination_id, transport_type, board_type,
                           description, highlights, included, not_included, content_hash, is_active)
        SELECT s.id, s.agency_id, r.n::text,
               CASE WHEN r.n % 30 = 0 THEN 'TRANSPORT' ELSE 'PACKAGE' END,
               'Ponuda ' || r.n, 'ponuda-' || r.n, 'https://example.com/' || r.n,
               CASE WHEN r.n % 30 <> 0 THEN h.id END, h.destination_id,
               CASE WHEN r.n % 30 = 0 THEN 'BUS'
                    WHEN r.n % 6 = 0 OR r.n % 10 = 1 THEN 'OWN'
                    ELSE (ARRAY['BUS', 'PLANE'])[1 + r.n % 2] END,
               (ARRAY['BB', 'HB', 'AI', 'NONE'])[1 + r.n % 4],
               repeat('Opis izmisljene ponude za merenje brzine. ', 20),
               '["Blizu plaze", "Porodicni hotel"]', '["Smestaj", "Prevoz"]', '["Taksa"]',
               md5(r.n::text), r.n % 10 <> 3
        FROM (SELECT n, random() AS pick FROM generate_series(1, {offers}) n) r
        JOIN (SELECT id, agency_id, row_number() OVER (ORDER BY id) AS k
              FROM source WHERE adapter_key = 'load') s
          ON s.k = (r.n - 1) / {per_source} + 1
        JOIN hotel h ON h.n = 1 + CASE
            WHEN r.n % 6 IN (0, 5) THEN ((r.n + 1) / 2 * 7919) % (SELECT count(*) FROM hotel)
            ELSE floor(r.pick * (SELECT count(*) FROM hotel))::bigint END
        ORDER BY r.n;

        INSERT INTO surcharge (offer_id, name, kind, unit, amount, currency, payable)
        SELECT id, 'Boravisna taksa', 'MANDATORY', 'PER_PERSON_PER_NIGHT', 1.5, 'EUR', 'ON_SITE'
        FROM offer WHERE id % 2 = 0;
        """,
    ),
    (
        # Na svakih 14 dana, od pre mesec dana do pet meseci unapred. Par ima iste termine.
        "termini",
        """
        INSERT INTO departure (offer_id, start_date, end_date, nights, transport_type,
                               gone_at, sold_out_at)
        SELECT id, start_date, start_date + nights, nights, transport_type,
               CASE WHEN state = 2 THEN now() - interval '3 days' END,
               CASE WHEN state = 1 THEN now() - interval '10 days' END
        FROM (
            SELECT o.id, o.transport_type, (o.id * 31 + k) % 25 AS state,
                   current_date - 30 + (((o.external_id::int + 1) / 2 * 37) % 14)::int + k * 14
                       AS start_date,
                   (ARRAY[7, 10, 10, 14])[1 + ((o.external_id::int + 1) / 2) % 4] AS nights
            FROM offer o, generate_series(0, 11) k
            ORDER BY o.id, k
        ) d;
        """,
    ),
    (
        "cene",
        """
        INSERT INTO price_option (departure_id, offer_id, room_code, room_name, capacity_adults,
                                  capacity_extra, capacity_total, slot, amount)
        SELECT d.id, d.offer_id, '1/' || (k + 1), 'Soba ' || (k + 1), k + 1, 0, k + 1, 'ADULT',
               150 + (d.offer_id * 97 + d.id * 13) % 900 + 20 * (3 - k)
        FROM departure d, generate_series(1, 3) k
        ORDER BY d.id, k;
        """,
    ),
    (
        "decje cene",
        """
        INSERT INTO price_option (departure_id, offer_id, room_code, room_name, capacity_adults,
                                  capacity_extra, capacity_total, slot, child_age_from,
                                  child_age_to, amount)
        SELECT d.id, d.offer_id, '1/2+2', 'Porodicna soba', 2, 2, 4, c.slot, c.age_from,
               c.age_to, round((150 + (d.offer_id * 97 + d.id * 13) % 900) * c.share)
        FROM departure d,
             (VALUES ('ADULT', NULL, NULL, 0.95), ('CHILD', 2, 6, 0.4),
                     ('CHILD', 7, 13, 0.6), ('INFANT', 0, 1, 0.05))
                 AS c(slot, age_from, age_to, share)
        ORDER BY d.id;
        """,
    ),
    (
        "indeks cena",
        """
        INSERT INTO departure_price_index (departure_id, offer_id, pax, rooms_used, total_amount,
                                           total_rsd, per_person_rsd, currency, fx_rate,
                                           fx_source, plan)
        SELECT id, offer_id, pax, (pax + 3) / 4, pp * pax, round(pp * pax * 117.20, 2),
               round(pp * 117.20, 2), 'EUR', 117.20, 'FALLBACK',
               jsonb_build_array(jsonb_build_object(
                   'room_code', '1/4', 'room_name', 'Soba 4', 'count', (pax + 3) / 4))
        FROM (SELECT id, offer_id, (150 + (offer_id * 97 + id * 13) % 900)::numeric AS pp
              FROM departure) d, generate_series(1, 8) pax
        ORDER BY id, pax;
        """,
    ),
]


def main(argv: list[str]) -> int:
    url = os.environ.get("DATABASE_URL", "")
    if not is_local_database(url, port="5436", dbname="kudaputujem_load"):
        print(
            "Odbijeno: DATABASE_URL mora da bude postgres-load, localhost:5436/kudaputujem_load. "
            "Ništa nije upisano.",
            file=sys.stderr,
        )
        return 1
    if len(argv) != 1 or not argv[0].isdecimal() or int(argv[0]) < 1:
        print("Zadaje se broj izvora, npr. 100.", file=sys.stderr)
        return 2
    sources = int(argv[0])
    values = {
        "sources": sources,
        "offers": sources * OFFERS_PER_SOURCE,
        "per_source": OFFERS_PER_SOURCE,
    }
    with psycopg.connect(url) as conn:
        for name, sql in _STEPS:
            started = time.perf_counter()
            # `values` su celi brojevi odavde, ne ulaz korisnika.
            conn.execute(sql.format(**values).encode())
            print(f"{name}: {time.perf_counter() - started:.0f} s", flush=True)
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("VACUUM ANALYZE")
        for table in ("offer", "departure", "price_option", "departure_price_index"):
            size = f"pg_size_pretty(pg_total_relation_size('{table}'))"
            query = f"SELECT count(*), {size} FROM {table}"
            print(table, *(conn.execute(query.encode()).fetchone() or ()))
        total = conn.execute("SELECT pg_size_pretty(pg_database_size(current_database()))")
        print("baza", *(total.fetchone() or ()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
