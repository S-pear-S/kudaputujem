"""Istorija cena: nov red samo kad se cena promeni (`docs/design/istorija-cena-v1.md`).

Poredi se ono što sada piše u `price_option` sa redovima koji još nisu zatvoreni. Zato isti poziv
pokriva i novu cenu, i promenu, i termin koji je nestao ili se vratio.
"""

from __future__ import annotations

from typing import LiteralString

import psycopg

from .. import db

# Sve što čini jednu objavljenu cenu. Razlika u bilo čemu od ovoga je druga cena.
_COLUMNS: tuple[LiteralString, ...] = (
    "departure_id", "room_code", "room_name", "capacity_adults", "capacity_extra", "min_paying",
    "slot", "pricing_basis", "board_type", "child_age_from", "child_age_to", "min_stay_nights",
    "amount", "currency",
)
_NAMES: LiteralString = ", ".join(_COLUMNS)
_PUBLISHED: LiteralString = ", ".join(["p." + column for column in _COLUMNS])
_RECORDED: LiteralString = ", ".join(["h." + column for column in _COLUMNS])

_RECORD: LiteralString = f"""
    WITH published AS (
        SELECT DISTINCT {_PUBLISHED}
        FROM price_option p JOIN departure d ON d.id = p.departure_id
        WHERE d.offer_id = %(offer_id)s AND d.gone_at IS NULL
    ), recorded AS (
        SELECT h.id, {_RECORDED}
        FROM price_history h JOIN departure d ON d.id = h.departure_id
        WHERE d.offer_id = %(offer_id)s AND h.valid_to IS NULL
    ), closed AS (
        UPDATE price_history SET valid_to = now()
        WHERE id IN (
            SELECT h.id FROM recorded h
            WHERE NOT EXISTS (
                SELECT FROM published p WHERE p.departure_id = h.departure_id
                    AND ({_PUBLISHED}) IS NOT DISTINCT FROM ({_RECORDED})
            )
        )
    )
    INSERT INTO price_history ({_NAMES})
    SELECT {_NAMES} FROM published
    EXCEPT
    SELECT {_NAMES} FROM recorded
"""  # nosec B608  # umeću se samo konstante iz ovog fajla


def record(conn: psycopg.Connection[db.Row], offer_id: int) -> None:
    """Poziva se u transakciji koja je upisala ponudu, posle upisa cena."""
    conn.execute(_RECORD, {"offer_id": offer_id})
