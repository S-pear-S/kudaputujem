"""Istorija doplata: nov red samo kad se doplata promeni (`docs/design/istorija-cena-v1.md`).

Isto pravilo kao `price_history`, uz razliku da doplata može da važi za celu ponudu: tada je
`departure_id` prazan.
"""

from __future__ import annotations

from typing import LiteralString

import psycopg

from .. import db

# Sve što čini jednu objavljenu doplatu. Tekst agencije nije ovde, jer nova rečenica nije nova cena.
_COLUMNS: tuple[LiteralString, ...] = (
    "departure_id", "code", "name", "kind", "unit", "amount", "currency", "payable",
)
_NAMES: LiteralString = ", ".join(_COLUMNS)
_SURCHARGE: LiteralString = ", ".join(["s." + column for column in _COLUMNS])
_PUBLISHED: LiteralString = ", ".join(["p." + column for column in (*_COLUMNS, "copies")])
_RECORDED: LiteralString = ", ".join(["h." + column for column in (*_COLUMNS, "copies")])

_RECORD: LiteralString = f"""
    WITH published AS (
        SELECT {_NAMES}, count(*)::int AS copies FROM (
            SELECT DISTINCT {_SURCHARGE}, s.raw_text
            FROM surcharge s LEFT JOIN departure d ON d.id = s.departure_id
            WHERE s.offer_id = %(offer_id)s AND d.gone_at IS NULL
        ) each_once GROUP BY {_NAMES}
    ), recorded AS (
        SELECT h.id, {_RECORDED} FROM surcharge_history h
        WHERE h.offer_id = %(offer_id)s AND h.valid_to IS NULL
    ), closed AS (
        UPDATE surcharge_history SET valid_to = now()
        WHERE id IN (
            SELECT h.id FROM recorded h
            WHERE NOT EXISTS (
                SELECT FROM published p WHERE ({_PUBLISHED}) IS NOT DISTINCT FROM ({_RECORDED})
            )
        )
    )
    INSERT INTO surcharge_history (offer_id, {_NAMES}, copies)
    SELECT %(offer_id)s, fresh.* FROM (
        SELECT {_NAMES}, copies FROM published
        EXCEPT
        SELECT {_NAMES}, copies FROM recorded
    ) fresh
"""  # nosec B608  # umeću se samo konstante iz ovog fajla


def record(conn: psycopg.Connection[db.Row], offer_id: int) -> None:
    """Poziva se u transakciji koja je upisala ponudu, posle upisa doplata."""
    conn.execute(_RECORD, {"offer_id": offer_id})
