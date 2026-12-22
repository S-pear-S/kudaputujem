"""Broj pretraga bez rezultata po danu i odredištu (I3, `docs/design/funkcije-v1.md`).

Bez oznake posetioca: upisuje se samo dan, odredište i zbir. Govori koja odredišta i agencije
treba dodati sledeće. Broji se svaki zahtev, i onaj na koji odgovori keš.
"""

from __future__ import annotations

import json
import logging
from datetime import date

from fastapi import Response

from .. import db
from .models import SearchParams

log = logging.getLogger(__name__)

_COUNT = """
    INSERT INTO search_miss (day, destination_id)
    SELECT %(day)s, id FROM destination
    WHERE slug = %(slug)s::text OR id = %(id)s::bigint
    ON CONFLICT (day, destination_id) DO UPDATE SET searches = search_miss.searches + 1
"""


def is_miss(params: SearchParams, response: Response) -> bool:
    """Pretraga po odredištu, prva strana, bez ijedne ponude. Druge strane i filteri na njima
    nisu nova pretraga."""
    if not params.has_destination or params.page != 1:
        return False
    total: int = json.loads(bytes(response.body))["total"]
    return total == 0


def record(params: SearchParams, response: Response, today: date) -> None:
    if not is_miss(params, response):
        return
    try:
        with db.public_transaction() as conn:
            conn.execute(
                _COUNT,
                {"day": today, "slug": params.destination_slug, "id": params.destination_id},
            )
    except Exception:
        # Brojač ne sme da obori pretragu; neuspeh se vidi u logu i u praćenju grešaka.
        log.exception("Pretraga bez rezultata nije upisana")
