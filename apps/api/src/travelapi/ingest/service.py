"""Prima batch ponuda od skrepera.

Jedna loša ponuda ne obara ceo batch — greška se broji i vraća u odgovoru sa
`external_id`-jem, da skreper može tačno da kaže koja stranica je problem. Batch koji bi pao
ceo bi značio da adapter ne može da napreduje dok se ne popravi jedan hotel sa čudnim
HTML-om, a to je pogrešna razmena.

Otpornost ovde pokriva ono što PYDANTIC ne može da proveri unapred: greške u bazi
(constraint, konekcija) i eventualna poslovna pravila koja zavise od stanja baze, ne samo
od oblika JSON-a. Ono što pydantic već validira pri parsiranju HTTP tela (obavezna polja,
datumi u ispravnom redosledu, ...) nikad ne stigne ovamo kao pojedinačna loša stavka —
ceo zahtev se odbija sa 400 (`errors.py`) pre nego što handler i vidi batch.

Serija koju skreper pošalje ponovo, jer nije dobio odgovor, prepoznaje se po `batch_key` i broji
jednom. Ishod po ključu stoji u `crawl_run.stats`, upisan zajedno sa brojačima.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal

import psycopg
from psycopg.types.json import Jsonb
from travelcore.limits import offer_problems, trimmed
from travelcore.models import IngestBatch, IngestResult, OfferIn
from travelcore.normalize.text import normalize
from travelcore.surcharges import surcharge_warnings

from .. import db
from ..common.offer_link import leads_to_agency
from ..config import settings
from ..crawl.service import find_source, require_running
from ..errors import BadRequestError, ConflictError, NotFoundError
from ..pricing.price_index import current_rate
from . import writer

log = logging.getLogger(__name__)


def _check_size(offer: OfferIn) -> None:
    """Previše termina ili cena ne može da bude prava ponuda, a solver bi na njoj radio dugo
    (ZADATAK 107). Takva ponuda se odbija cela, kao druge greške u podacima."""
    if len(offer.departures) > settings.max_departures_per_offer:
        raise ValueError(
            f"{len(offer.departures)} termina, najviše je {settings.max_departures_per_offer}"
        )
    for departure in offer.departures:
        if len(departure.prices) > settings.max_prices_per_departure:
            raise ValueError(
                f"termin {departure.start_date} ima {len(departure.prices)} cena, "
                f"najviše je {settings.max_prices_per_departure}"
            )
    # Tekstovi i liste (bezbednost-v2 B3): razlog nosi najvise tri mesta, da poruka ostane kratka.
    if problems := offer_problems(offer):
        raise ValueError("; ".join(problems[:3]))


def _price_ceilings(batch: IngestBatch) -> dict[str, Decimal]:
    """Najveca cena u svakoj valuti iz serije: `max_price_eur` preracunat po kursu koji vazi u
    indeksu. Valuta bez kursa nema granicu; njene cene ionako ne ulaze u indeks."""
    currencies = {
        price.currency for offer in batch.offers for d in offer.departures for price in d.prices
    }
    ceilings: dict[str, Decimal] = {"EUR": settings.max_price_eur}
    with db.transaction() as conn:
        eur = current_rate(conn, "EUR")
        for currency in currencies - {"EUR"}:
            rate = current_rate(conn, currency)
            if eur is not None and rate is not None:
                ceiling = settings.max_price_eur * eur.rsd / rate.rsd
                ceilings[currency] = ceiling.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return ceilings


def _check_prices(offer: OfferIn, ceilings: dict[str, Decimal]) -> None:
    for departure in offer.departures:
        for price in departure.prices:
            ceiling = ceilings.get(price.currency)
            for amount in (price.amount, price.original_amount):
                if ceiling is not None and amount is not None and amount > ceiling:
                    raise ValueError(
                        f"termin {departure.start_date} {price.room_code}: {amount} "
                        f"{price.currency} je više od granice {ceiling} {price.currency}"
                    )


def ingest(batch: IngestBatch) -> IngestResult:
    if len(batch.offers) > settings.max_offers_per_batch:
        raise BadRequestError(
            f"Batch ima {len(batch.offers)} ponuda, maksimum je {settings.max_offers_per_batch}",
            "batch_too_large",
        )

    source = find_source(batch.source_slug)
    with db.transaction() as conn:
        previous = _previous_result(conn, batch, source.id)
    if previous is not None:
        log.info("Serija %s runde %d je već upisana", batch.batch_key, batch.run_id)
        return previous
    ceilings = _price_ceilings(batch)
    errors: list[str] = []
    warnings: list[str] = []
    created = updated = unchanged = failed = 0
    completeness_sum = 0.0
    without_place: Counter[str] = Counter()

    for received in batch.offers:
        offer, cut = trimmed(received)
        completeness_sum += offer.completeness_score()
        for text in (*cut, *surcharge_warnings(offer)):
            warnings.append(f"{offer.external_id}: {text}")
            log.warning("Ponuda %s sa izvora %s: %s", offer.external_id, source.slug, text)
        if batch.dry_run:
            continue

        try:
            if not leads_to_agency(offer.url, source.base_url, source.link_domains):
                raise ValueError(f"link ne vodi na sajt agencije: {offer.url}")
            _check_size(offer)
            _check_prices(offer, ceilings)
            result = writer.write(offer, source.id, source.agency_id)
        except psycopg.Error:
            failed += 1
            errors.append(f"{offer.external_id}: greška u bazi")
            log.error(
                "Greška u bazi za ponudu %s sa izvora %s", offer.external_id, source.slug,
                exc_info=True,
            )
        except ValueError as exc:
            failed += 1
            errors.append(f"{offer.external_id}: {exc}")
            log.warning("Odbijena ponuda %s sa izvora %s: %s", offer.external_id, source.slug, exc)
        else:
            if not result.has_place:
                without_place[(offer.destination_raw or "").strip()] += 1
            if result.outcome is writer.Outcome.CREATED:
                created += 1
            elif result.outcome is writer.Outcome.UPDATED:
                updated += 1
            else:
                unchanged += 1

    # Jedan red po mestu, ne po ponudi: novo mesto obično ima celu tabelu ponuda.
    rejected = _rejected_places(source.id, without_place)
    for name, count in without_place.most_common():
        if normalize(name) in rejected:
            continue
        text = f"nepoznato mesto {name[:80]!r}" if name else "ponuda bez mesta"
        warnings.append(f"{text}, ponuda: {count}, nema ih u pretrazi po mestu")
        log.warning("Izvor %s: %s", source.slug, warnings[-1])

    outcome = IngestResult(
        received=len(batch.offers),
        created=created,
        updated=updated,
        unchanged=unchanged,
        failed=failed,
        errors=errors[:50],
        warnings=warnings[:50],
        warning_count=len(warnings),
    )
    if not batch.dry_run:
        with db.transaction() as conn:
            # Ista serija je mogla da stigne i dok je ova još trajala.
            previous = _previous_result(conn, batch, source.id)
            if previous is not None:
                return previous
            conn.execute(
                """
                UPDATE crawl_run SET
                    stats = CASE WHEN %(key)s::text IS NULL THEN stats ELSE
                        stats || jsonb_build_object('batches',
                            COALESCE(stats -> 'batches', '{}')
                            || jsonb_build_object(%(key)s::text, %(outcome)s::jsonb))
                    END,
                    items_created = items_created + %(created)s,
                    items_updated = items_updated + %(updated)s,
                    items_unchanged = items_unchanged + %(unchanged)s,
                    items_failed = items_failed + %(failed)s
                WHERE id = %(run_id)s
                """,
                {
                    "created": created,
                    "updated": updated,
                    "unchanged": unchanged,
                    "failed": failed,
                    "run_id": batch.run_id,
                    "key": batch.batch_key,
                    "outcome": Jsonb(outcome.model_dump(mode="json")),
                },
            )

    avg_completeness = round(completeness_sum / len(batch.offers), 3) if batch.offers else 0.0
    log.debug(
        "Batch %d ponuda sa izvora %s: +%d ~%d =%d !%d, prosečna popunjenost %.1f%%",
        len(batch.offers), source.slug, created, updated, unchanged, failed, avg_completeness * 100,
    )

    return outcome


def _rejected_places(source_id: int, names: Iterable[str]) -> set[str]:
    """Imena koja je vlasnik u pregledu odbio (`travelapi.review`): o njima je već odlučeno."""
    with db.transaction() as conn:
        rows = conn.execute(
            """
            SELECT normalized FROM destination_alias
            WHERE status = 'REJECTED' AND (source_id IS NULL OR source_id = %(source_id)s)
              AND normalized = ANY(%(names)s::text[])
            """,
            {"source_id": source_id, "names": [normalize(name) for name in names]},
        ).fetchall()
    return {row["normalized"] for row in rows}


def _previous_result(
    conn: psycopg.Connection[db.Row], batch: IngestBatch, source_id: int
) -> IngestResult | None:
    """Ishod iste serije ako je već upisana. Odbija seriju za zatvoren ili tuđ krug."""
    row = conn.execute(
        """
        SELECT status, stats -> 'batches' -> %(key)s::text AS outcome
        FROM crawl_run WHERE id = %(run_id)s AND source_id = %(source_id)s FOR UPDATE
        """,
        {"run_id": batch.run_id, "source_id": source_id, "key": batch.batch_key},
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Runda {batch.run_id} izvora '{batch.source_slug}'", "run_not_found")
    require_running(batch.run_id, row["status"])
    if row["outcome"] is None:
        return None
    previous = IngestResult.model_validate(row["outcome"])
    if previous.received != len(batch.offers):
        raise ConflictError(f"Serija {batch.batch_key} je već poslata sa drugim ponudama")
    return previous
