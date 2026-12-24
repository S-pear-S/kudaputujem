"""source rules required

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-24 00:00:00.000000

Izvrsava V35__source_rules_required.sql doslovno preko sirovog DBAPI kursora (vidi
migrations/_raw_sql.py). Ukljucen izvor mora da ima upisano pravilo za uzrast i najmanji
broj ponuda.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _raw_sql import exec_sql_file

# revision identifiers, used by Alembic.
revision: str = "0035"
down_revision: str | Sequence[str] | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "V35__source_rules_required.sql"


def upgrade() -> None:
    exec_sql_file(_SQL_FILE)


def downgrade() -> None:
    raise NotImplementedError(
        "Migracije 'Kuda putujem' su jednosmerne. Vracanje unazad se radi rucno."
    )
