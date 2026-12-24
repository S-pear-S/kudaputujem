"""Obavezne doplate iz baze, u obliku koji sabira `travelcore.surcharges`."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

import psycopg
from travelcore.enums import Payable, SurchargeCode, SurchargeKind, SurchargeUnit
from travelcore.models import SurchargeIn
from travelcore.surcharges import Applied, applied

from .. import db


@dataclass(frozen=True)
class OfferSurcharges:
    """Doplate jedne ponude: zajedničke, i one koje važe samo za jedan termin."""

    shared: list[SurchargeIn] = field(default_factory=list)
    by_departure: dict[int, list[SurchargeIn]] = field(default_factory=lambda: defaultdict(list))

    def of(self, departure_id: int) -> Applied:
        return applied(self.shared, self.by_departure.get(departure_id, []))

    @property
    def currencies(self) -> set[str]:
        every: Iterable[SurchargeIn] = (
            *self.shared,
            *(s for group in self.by_departure.values() for s in group),
        )
        return {s.currency for s in every if s.currency is not None and s.amount}


def read_mandatory(
    conn: psycopg.Connection[db.Row], offer_ids: Sequence[int]
) -> dict[int, OfferSurcharges]:
    """Sve obavezne doplate ovih ponuda. Ponuda bez njih ima prazan unos."""
    found = {offer_id: OfferSurcharges() for offer_id in offer_ids}
    rows = conn.execute(
        """
        SELECT offer_id, departure_id, code, name, kind, unit, amount, currency, payable, raw_text
        FROM surcharge WHERE offer_id = ANY(%(ids)s) AND kind = 'MANDATORY'
        ORDER BY id
        """,
        {"ids": list(offer_ids)},
    )
    for row in rows:
        surcharge = SurchargeIn(
            code=SurchargeCode(row["code"] or SurchargeCode.OTHER),
            name=row["name"],
            kind=SurchargeKind(row["kind"]),
            unit=SurchargeUnit(row["unit"]),
            amount=row["amount"],
            currency=row["currency"],
            payable=Payable(row["payable"]),
            raw_text=row["raw_text"],
        )
        offer = found[row["offer_id"]]
        if row["departure_id"] is None:
            offer.shared.append(surcharge)
        else:
            offer.by_departure[row["departure_id"]].append(surcharge)
    return found
