"""source max run minutes

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-24 00:00:00.000000

Izvrsava V36__source_max_run_minutes.sql doslovno preko sirovog DBAPI kursora (vidi
migrations/_raw_sql.py). Najduze trajanje kruga, podrazumevano 3 sata.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _raw_sql import exec_sql_file

# revision identifiers, used by Alembic.
revision: str = "0036"
down_revision: str | Sequence[str] | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "V36__source_max_run_minutes.sql"


def upgrade() -> None:
    exec_sql_file(_SQL_FILE)


def downgrade() -> None:
    raise NotImplementedError(
        "Migracije 'Kuda putujem' su jednosmerne. Vracanje unazad se radi rucno."
    )
