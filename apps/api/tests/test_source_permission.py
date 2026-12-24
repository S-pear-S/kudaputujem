"""V5: baza ne dozvoljava uključen izvor bez proverene dozvole. V7: verdikti dva izvora.
V37: pravilo za uzrast deteta i najmanji broj ponuda su beleška, ne uslov (V35 ih je tražio).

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
from travelcore.enums import AcquisitionMode, ChildAgeVerdict, RobotsVerdict, TosVerdict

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
    "child_age_verdict": "NOT_STATED",
    "child_age_checked_at": _NOW,
    "expected_min_items": 5,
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
    without_robots = {"robots_verdict": "UNKNOWN", "robots_checked_at": None}
    feed = {**_FULL_PERMISSION, **without_robots, "acquisition_mode": "FEED"}
    assert _insert_source(conn, **feed)


@pytest.mark.parametrize(
    "missing",
    [
        {"child_age_verdict"},
        {"child_age_checked_at"},
        {"expected_min_items"},
        {"child_age_verdict", "child_age_checked_at", "expected_min_items"},
    ],
    ids=["verdikt", "datum", "najmanje-ponuda", "sve"],
)
def test_ukljucen_bez_upisanog_pravila_se_prima(
    conn: psycopg.Connection[Any], missing: set[str]
) -> None:
    """Još jedan izvor vredi više od svakog detalja (ADR 0006). Važi današnji račun."""
    columns = {key: value for key, value in _FULL_PERMISSION.items() if key not in missing}
    assert _insert_source(conn, **columns)
    row = conn.execute(
        "SELECT child_age_upper, child_age_on FROM source WHERE slug = 'test-dozvola'"
    ).fetchone()
    assert row == ("EXCLUSIVE", "DEPARTURE")


@pytest.mark.parametrize(
    ("rule", "constraint"),
    [
        ({"child_age_upper": "INCLUSIVE"}, "ck_source_child_age_not_stated"),
        ({"child_age_on": "RETURN"}, "ck_source_child_age_not_stated"),
        ({"expected_min_items": 0}, "ck_source_expected_min_items"),
    ],
)
def test_pravilo_koje_nema_smisla_se_odbija(
    conn: psycopg.Connection[Any], rule: dict[str, Any], constraint: str
) -> None:
    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        _insert_source(conn, **{**_FULL_PERMISSION, **rule})
    assert exc.value.diag.constraint_name == constraint


def test_navedeno_pravilo_sme_da_se_razlikuje(conn: psycopg.Connection[Any]) -> None:
    stated = {"child_age_verdict": "STATED", "child_age_upper": "INCLUSIVE"}
    assert _insert_source(conn, **{**_FULL_PERMISSION, **stated})


@pytest.mark.parametrize("slug", ["soleazur-grcka", "oktopod-grcka"])
def test_v35_postojeci_izvori_ostaju_ukljuceni(conn: psycopg.Connection[Any], slug: str) -> None:
    row = conn.execute(
        "SELECT is_enabled, child_age_verdict, child_age_upper, child_age_on, expected_min_items"
        " FROM source WHERE slug = %s",
        (slug,),
    ).fetchone()
    assert row == (True, "NOT_STATED", "EXCLUSIVE", "DEPARTURE", 20)


@pytest.mark.parametrize(
    ("slug", "robots", "tos_url"),
    [
        ("soleazur-grcka", "ALLOW_EXPLICIT", "https://soleazur.rs/oup"),
        ("oktopod-grcka", "ALLOW_NO_ROBOTS", None),
    ],
)
def test_v7_verdicts(
    conn: psycopg.Connection[Any], slug: str, robots: str, tos_url: str | None
) -> None:
    row = conn.execute(
        """
        SELECT is_enabled, acquisition_mode, tos_verdict, robots_verdict, tos_url,
               (tos_checked_at AT TIME ZONE 'Europe/Belgrade')::date::text,
               (robots_checked_at AT TIME ZONE 'Europe/Belgrade')::date::text,
               tos_rights
        FROM source WHERE slug = %s
        """,
        (slug,),
    ).fetchone()
    assert row is not None
    assert row[:7] == (
        True,
        "HTML",
        "ALLOW_WITH_CONDITIONS",
        robots,
        tos_url,
        "2026-12-19",
        "2026-12-19",
    )
    assert set(row[7]) == {
        "atribucija",
        "kes_i_sopstvena_baza",
        "slike",
        "komercijalna_upotreba",
    }


@pytest.mark.parametrize("slug", ["soleazur-grcka", "oktopod-grcka"])
def test_enabled_source_cannot_lose_its_verdict(conn: psycopg.Connection[Any], slug: str) -> None:
    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        conn.execute("UPDATE source SET tos_verdict = 'UNKNOWN' WHERE slug = %s", (slug,))
    assert exc.value.diag.constraint_name == _ENABLED_CHECK


@pytest.mark.parametrize(
    "column", ["acquisition_mode", "robots_verdict", "tos_verdict", "child_age_verdict"]
)
def test_unknown_enum_value_is_rejected(conn: psycopg.Connection[Any], column: str) -> None:
    with pytest.raises(psycopg.errors.CheckViolation) as exc:
        _insert_source(conn, **{column: "NE_POSTOJI"})
    assert exc.value.diag.constraint_name == f"ck_source_{column}"


@pytest.mark.parametrize(
    ("column", "value"),
    [("acquisition_mode", m.value) for m in AcquisitionMode]
    + [("robots_verdict", v.value) for v in RobotsVerdict]
    + [("tos_verdict", v.value) for v in TosVerdict]
    + [("child_age_verdict", v.value) for v in ChildAgeVerdict],
)
def test_every_enum_member_is_accepted(
    conn: psycopg.Connection[Any], column: str, value: str
) -> None:
    """Enum i CHECK moraju da se slažu (§8 pravilo 1)."""
    assert _insert_source(conn, **{column: value}) is False
