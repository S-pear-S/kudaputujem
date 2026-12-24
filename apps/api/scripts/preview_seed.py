"""Puni bazu za pregled ponudama iz fixture-a, za lokalni pregled sajta. Uputstvo: docs/PREGLED.md.

Ponude dolaze iz fixture-a (sačuvane stranice agencija), kroz prave parsere i pravi ingest,
bez mreže. Uz njih ide jedan izmišljen prevoz, od agencije koja ne postoji, da se vidi red sa
prevozom drugih agencija. Može da se pokrene više puta.

Radi samo nad `postgres-preview` (port 5435); svaku drugu bazu, i test bazu, odbija pre povezivanja.
"""

from __future__ import annotations

import os
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

from travelcore.enums import ProductKind, TransportType
from travelcore.models import DepartureIn, IngestBatch, OfferIn, PriceIn
from travelscrape.adapters.oktopod import parse_hotel_page
from travelscrape.adapters.soleazur import parse_price_page

from travelapi import db
from travelapi.config import is_preview_database
from travelapi.crawl import service as crawl
from travelapi.crawl.models import FinishRunRequest, StartRunRequest
from travelapi.ingest import service as ingest

FIXTURES = Path(__file__).resolve().parents[3] / "apps" / "scrapers" / "tests" / "fixtures"

# Dan prema kome parser Oktopoda pogađa godinu kad je nema u tekstu. Isti je kao PREVIEW_TODAY
# u uputstvu.
FIXTURE_DAY = date(2026, 8, 16)

# Isti slug za agenciju i za izvor.
EXAMPLE_SLUG = "primer-prevoz"


def preview_offers() -> list[tuple[str, list[OfferIn]]]:
    """Ponude po izvoru."""
    soleazur = (FIXTURES / "soleazur" / "display_prices.html").read_text(encoding="utf-8")
    oktopod = (FIXTURES / "oktopod" / "putovanje_vila_penny.html").read_text(encoding="utf-8")
    penny_url = "https://www.oktopod.rs/sr/putovanje/vila-penny-hanioti/8339"
    return [
        ("soleazur-grcka", parse_price_page(soleazur)),
        ("oktopod-grcka", parse_hotel_page(oktopod, penny_url, reference=FIXTURE_DAY)),
        (EXAMPLE_SLUG, [_example_transport()]),
    ]


def _example_transport() -> OfferIn:
    """Polazak dan pre termina smeštaja na Kefaloniji (22.08. do 01.09.)."""
    return OfferIn(
        source_slug=EXAMPLE_SLUG,
        external_id="primer-autobus-kefalonija",
        product_kind=ProductKind.TRANSPORT,
        title="PRIMER, izmišljeno: autobus Beograd do Kefalonije",
        url="https://example.com/",
        destination_raw="Kefalonija",
        transport_type=TransportType.BUS,
        departures=[
            DepartureIn(
                start_date=date(2026, 8, 21),
                end_date=date(2026, 9, 1),
                transport_type=TransportType.BUS,
                departure_place_raw="Beograd",
                prices=[PriceIn(room_code="sediste", capacity_adults=1, amount=Decimal("60"))],
            )
        ],
    )


def _add_example_source() -> None:
    """Izmišljena agencija i izvor. FEED, jer nema sajta čiji bi robots.txt mogao da se pročita."""
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO agency (slug, name, website_url, country_code, product_kinds, is_active)
            VALUES (%(slug)s, 'PRIMER (izmišljena agencija)', 'https://example.com', 'RS',
                    ARRAY['TRANSPORT'], TRUE)
            ON CONFLICT (slug) DO NOTHING
            """,
            {"slug": EXAMPLE_SLUG},
        )
        conn.execute(
            """
            INSERT INTO source (
                agency_id, slug, label, base_url, adapter_key, product_kind,
                acquisition_mode, tos_verdict, tos_checked_at, tos_rights,
                child_age_verdict, child_age_checked_at, expected_min_items, is_enabled
            )
            SELECT id, slug, 'PRIMER (izmišljen izvor)', 'https://example.com', 'primer',
                   'TRANSPORT', 'FEED', 'ALLOW', now(),
                   '{"napomena": "izmisljen izvor, samo za pregled"}',
                   'NOT_STATED', now(), 1, TRUE
            FROM agency WHERE slug = %(slug)s
            ON CONFLICT (slug) DO NOTHING
            """,
            {"slug": EXAMPLE_SLUG},
        )


def _ingest(slug: str, offers: list[OfferIn]) -> bool:
    run_id = crawl.start(StartRunRequest(source_slug=slug, scraper_version="preview")).run_id
    result = ingest.ingest(IngestBatch(run_id=run_id, source_slug=slug, offers=offers))
    ok = bool(offers) and result.failed == 0
    crawl.finish(
        run_id,
        FinishRunRequest(
            status="OK" if ok else "FAILED", items_found=len(offers), items_failed=result.failed
        ),
    )
    print(f"{slug}: {len(offers)} ponuda, neuspelih {result.failed}")
    for error in result.errors:
        print(f"  {error}", file=sys.stderr)
    return ok


def seed() -> bool:
    """Bez provere baze; nju radi `main`."""
    _add_example_source()
    results = [_ingest(slug, offers) for slug, offers in preview_offers()]
    return all(results)


def main() -> int:
    # Iz okruženja, ne iz podešavanja: ona bez DATABASE_URL čitaju .env, a tamo je razvojna baza.
    if not is_preview_database(os.environ.get("DATABASE_URL", "")):
        print(
            "Odbijeno: DATABASE_URL mora da bude postgres-preview, "
            "localhost:5435/kudaputujem_preview "
            "(docs/PREGLED.md). Ništa nije upisano.",
            file=sys.stderr,
        )
        return 1
    return 0 if seed() else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        db.close_pool()
