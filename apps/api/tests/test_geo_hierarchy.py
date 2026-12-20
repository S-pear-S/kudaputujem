"""Hijerarhija destinacija u bazi. Pretraga po regiji uključuje podređena mesta, pa mesto
pod pogrešnim roditeljem tiho ispada iz rezultata."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")


def _subtree(slug: str) -> set[str]:
    from travelapi import db

    with db.transaction() as conn:
        rows = conn.execute(
            """
            WITH RECURSIVE subtree AS (
                SELECT id, slug FROM destination WHERE slug = %(slug)s
                UNION
                SELECT d.id, d.slug FROM destination d JOIN subtree s ON d.parent_id = s.id
            )
            SELECT slug FROM subtree
            """,
            {"slug": slug},
        ).fetchall()
    return {row["slug"] for row in rows}


def test_mesta_sitonije_su_pod_sitonijom() -> None:
    assert _subtree("sitonija") == {
        "sitonija",
        "neos-marmaras",
        "nikiti",
        "sarti",
        "toroni",
        "vurvuru",
    }


def test_sitonija_sa_mestima_ostaje_pod_halkidikijem() -> None:
    halkidiki = _subtree("halkidiki")
    assert _subtree("sitonija") < halkidiki
    assert "hanioti" in halkidiki
    assert "hanioti" not in _subtree("sitonija")


def test_kefalonija_je_ostrvo_u_grckoj() -> None:
    assert _subtree("kefalonija") == {"kefalonija", "lassi"}
    assert _subtree("kefalonija") < _subtree("grcka")


@pytest.mark.parametrize("raw_name", ["Kefalonija", "KEFALONIA", "Lassi"])
def test_kefalonija_i_lassi_se_prepoznaju(raw_name: str) -> None:
    from travelapi import db
    from travelapi.geo.resolver import resolve

    with db.transaction() as conn:
        result = resolve(conn, raw_name)
    assert result.confident
    assert result.country_code == "GR"


@pytest.mark.database_owner
def test_v8_dopunjuje_ranije_upisane_ponude() -> None:
    """Ponuda upisana pre V8 ima nepromenjen sadržaj, pa je ingest više ne bi dopunio."""
    from travelapi import db

    path = Path(__file__).resolve().parents[1] / "migrations/sql/V8__kefalonija.sql"
    migration = path.read_text(encoding="utf-8")
    with db.transaction() as conn:
        offers = {
            name: conn.execute(
                """
                WITH acc AS (
                    INSERT INTO accommodation (slug, name) VALUES (%(id)s, 'Proba') RETURNING id
                )
                INSERT INTO offer (source_id, agency_id, external_id, product_kind, title, slug,
                                   url, content_hash, accommodation_id)
                SELECT s.id, s.agency_id, %(id)s, 'PACKAGE', 'Proba', 'proba',
                       'https://soleazur.rs', 'x', acc.id
                FROM source s, acc WHERE s.slug = 'soleazur-grcka'
                RETURNING id
                """,
                {"id": name},
            ).fetchone()
            for name in ("kefalonija-proba-v8__own", "krit-proba-v8__own")
        }
        conn.execute(
            "INSERT INTO destination_alias (source_id, raw_name, normalized, status) "
            "VALUES ((SELECT id FROM source WHERE slug = 'oktopod-grcka'), 'Kefalonija', "
            "'kefalonija', 'PENDING') ON CONFLICT DO NOTHING"
        )

        conn.execute(migration.encode())

        found = {}
        for name, offer in offers.items():
            assert offer is not None
            row = conn.execute(
                """
                SELECT od.slug AS offer_slug, o.country_code, ad.slug AS accommodation_slug
                FROM offer o
                JOIN accommodation a ON a.id = o.accommodation_id
                LEFT JOIN destination od ON od.id = o.destination_id
                LEFT JOIN destination ad ON ad.id = a.destination_id
                WHERE o.id = %(id)s
                """,
                offer,
            ).fetchone()
            assert row is not None
            found[name] = tuple(row.values())
        pending = conn.execute(
            "SELECT count(*) AS n FROM destination_alias "
            "WHERE normalized = 'kefalonija' AND status = 'PENDING'"
        ).fetchone()
        conn.rollback()

    assert found == {
        "kefalonija-proba-v8__own": ("kefalonija", "GR", "kefalonija"),
        "krit-proba-v8__own": (None, None, None),
    }
    assert pending == {"n": 0}
