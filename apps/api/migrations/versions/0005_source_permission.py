"""source permission

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-18 00:00:00.000000

Izvrsava V5__source_permission.sql doslovno preko sirovog DBAPI kursora (vidi
migrations/_raw_sql.py). Dodaje acquisition_mode, robots i tos verdikte na source, i
CHECK koji ne dozvoljava ukljucen izvor bez proverene dozvole. Postojeci izvori se gase.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _raw_sql import exec_sql_file

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "V5__source_permission.sql"


def upgrade() -> None:
    exec_sql_file(_SQL_FILE)


def downgrade() -> None:
    raise NotImplementedError(
        "Migracije 'Kuda putujem' su jednosmerne. Vracanje unazad se radi rucno."
    )
