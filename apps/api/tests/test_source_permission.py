"""V5: baza ne dozvoljava uključen izvor bez proverene dozvole.

Svaki test radi u transakciji koja se na kraju poništava, pa u bazi ne ostaje ništa.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest
from psycopg import sql
from travelcore.enums import AcquisitionMode, RobotsVerdict, TosVerdict

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL")

_NOW = datetime(2026, 12, 18, tzinfo=UTC)
_ENABLED_CHECK = "ck_source_enabled_requires_permission"
_FULL_PERMISSION: dict[str, Any] = {
    "is_enabled": True,
    "tos_verdict": "ALLOW",
    "tos_checked_at": _NOW,
    "robots_verdict": "ALLOW_NO_ROBOTS",
    "robots_checked_at": _NOW,
}


@pytest.fixture
def conn() -> Iterator[psycopg.Connection[Any]]:
    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL) as connection:
        yield connection
        connection.rollback()


def _insert_source(conn: psycopg.Connection[Any], **columns: Any) -> bool:
    """Upisuje nov izvor i vraća `is_enabled` kakav je završio u bazi."""
    values: dict[str, Any] = {
        "slug": "test-dozvola",
        "label": "Test dozvola",
        "base_url": "https://primer.rs",
        "adapter_key": "test",
        "product_kind": "PACKAGE",
        **columns,
    }
    query = sql.SQL(
        "INSERT INTO source (agency_id, {columns}) "
        "VALUES ((SELECT min(id) FROM agency), {values}) RETURNING is_enabled"
    ).format(
        columns=sql.SQL(", ").join(map(sql.Identifier, values)),
        values=sql.SQL(", ").join(map(sql.Placeholder, values)),
    )
    row = conn.execute(query, values).fetchone()
    assert row is not None
    return bool(row[0])


def test_new_source_is_disabled_by_default(conn: psycopg.Connection[Any]) -> None:
    assert _insert_source(conn) is False


@pytest.mark.parametrize(
    "override",
    [
        pytest.param({"tos_verdict": "UNKNOWN"}, id="uslovi-nisu-citani"),
        pytest.param({"tos_verdict": "DENY"}, id="uslovi-zabranjuju"),
        pytest.param({"tos_checked_at": None}, id="uslovi-bez-datuma"),
        pytest.param({"robots_verdict": "UNKNOWN"}, id="robots-nije-citan"),
        pytest.param({"robots_verdict": "DENY"}, id="robots-zabranjuje"),
        pytest.param({"robots_checked_at": None}, id="robots-bez-datuma"),
        pytest.param({"acquisition_mode": "FEED", "tos_verdict": "UNKNOWN"}, id="feed-bez-uslova"),
    ],
)
def test_enabled_without_full_permission_is_rejected(
    conn: psycopg.Connection[Any], override: dict[str, Any]
) -> None:
    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        _insert_source(conn, **{**_FULL_PERMISSION, **override})
    assert exc.value.diag.constraint_name == _ENABLED_CHECK


def test_enabled_with_no_verdicts_is_rejected(conn: psycopg.Connection[Any]) -> None:
    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        _insert_source(conn, is_enabled=True)
    assert exc.value.diag.constraint_name == _ENABLED_CHECK


@pytest.mark.parametrize("tos", ["ALLOW", "ALLOW_WITH_CONDITIONS"])
@pytest.mark.parametrize("robots", ["ALLOW_EXPLICIT", "ALLOW_NO_ROBOTS"])
def test_enabled_with_full_permission_is_accepted(
    conn: psycopg.Connection[Any], tos: str, robots: str
) -> None:
    assert _insert_source(
        conn, **{**_FULL_PERMISSION, "tos_verdict": tos, "robots_verdict": robots}
    )


def test_enabled_feed_does_not_need_robots_verdict(conn: psycopg.Connection[Any]) -> None:
    assert _insert_source(
        conn, is_enabled=True, acquisition_mode="FEED", tos_verdict="ALLOW", tos_checked_at=_NOW
    )


@pytest.mark.parametrize("column", ["acquisition_mode", "robots_verdict", "tos_verdict"])
def test_unknown_enum_value_is_rejected(conn: psycopg.Connection[Any], column: str) -> None:
    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        _insert_source(conn, **{column: "NE_POSTOJI"})
    assert exc.value.diag.constraint_name == f"ck_source_{column}"


@pytest.mark.parametrize(
    ("column", "value"),
    [("acquisition_mode", m.value) for m in AcquisitionMode]
    + [("robots_verdict", v.value) for v in RobotsVerdict]
    + [("tos_verdict", v.value) for v in TosVerdict],
)
def test_every_enum_member_is_accepted(
    conn: psycopg.Connection[Any], column: str, value: str
) -> None:
    """Enum i CHECK moraju da se slažu (§8 pravilo 1)."""
    assert _insert_source(conn, **{column: value}) is False
