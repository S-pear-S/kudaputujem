"""Uklanjanje agencije na njen zahtev (H6): izvor se gasi, verdikt postaje DENY sa datumom, a baza
odbija ponovno uključivanje."""

from __future__ import annotations

import contextlib
import io
import os
from collections.abc import Iterator
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from psycopg.rows import dict_row

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = [
    pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL"),
    pytest.mark.database_owner,  # komandu pokreće vlasnik, ne API
]

_SLUG = "oktopod-grcka"
_STATE = "SELECT is_enabled, tos_verdict, tos_checked_at FROM source WHERE slug = %(slug)s"


def _execute(query: str, **args: Any) -> list[dict[str, Any]]:
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        cursor = conn.execute(query, args)
        return cursor.fetchall() if cursor.description else []


@pytest.fixture(autouse=True)
def restore_source() -> Iterator[dict[str, Any]]:
    """Izvor se posle testa vraća tačno kakav je bio: ostali testovi računaju na njega."""
    (before,) = _execute(_STATE, slug=_SLUG)
    yield before
    _execute(
        "UPDATE source SET tos_verdict = %(tos_verdict)s, tos_checked_at = %(tos_checked_at)s,"
        " is_enabled = %(is_enabled)s WHERE slug = %(slug)s",
        slug=_SLUG,
        **before,
    )


def _run(argv: list[str], answer: str = "DA") -> tuple[int, str]:
    from travelapi.removal import main

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(argv, ask=lambda _: answer)
    return code, out.getvalue()


def test_uklanjanje_gasi_izvor_i_upisuje_deny_sa_datumom(restore_source: dict[str, Any]) -> None:
    assert restore_source["is_enabled"] is True
    code, out = _run([_SLUG])
    assert code == 0, out
    (after,) = _execute(_STATE, slug=_SLUG)
    assert (after["is_enabled"], after["tos_verdict"]) == (False, "DENY")
    today = datetime.now(ZoneInfo("Europe/Belgrade")).date()
    assert after["tos_checked_at"].astimezone(ZoneInfo("Europe/Belgrade")).date() == today
    assert "Uklonjeno: oktopod-grcka" in out


def test_baza_odbija_ponovno_ukljucivanje() -> None:
    _run([_SLUG])
    check = "ck_source_enabled_requires_permission"
    with pytest.raises(psycopg.errors.CheckViolation, match=check):
        _execute("UPDATE source SET is_enabled = TRUE WHERE slug = %(slug)s", slug=_SLUG)


def test_bez_potvrde_nista_se_ne_menja(restore_source: dict[str, Any]) -> None:
    code, out = _run([_SLUG], answer="da")
    assert code == 1
    assert "Nista nije promenjeno" in out
    assert _execute(_STATE, slug=_SLUG) == [restore_source]


def test_nepoznat_izvor() -> None:
    code, out = _run(["nema-takvog"])
    assert code == 1
    assert "Nema izvora 'nema-takvog'" in out


def test_kes_api_ja_zna_da_su_podaci_promenjeni() -> None:
    (before,) = _execute("SELECT version FROM data_version")
    _run([_SLUG])
    (after,) = _execute("SELECT version FROM data_version")
    assert after["version"] == before["version"] + 1
