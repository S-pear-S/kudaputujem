"""Hijerarhija destinacija u bazi. Pretraga po regiji uključuje podređena mesta, pa mesto
pod pogrešnim roditeljem tiho ispada iz rezultata."""

from __future__ import annotations

import os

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
