"""ingest role

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-23 00:00:00.000000

Izvrsava V29__ingest_role.sql doslovno preko sirovog DBAPI kursora (vidi
migrations/_raw_sql.py). Poseban korisnik baze za /internal (bezbednost-v2 B1).
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _raw_sql import exec_sql_file

# revision identifiers, used by Alembic.
revision: str = "0029"
down_revision: str | Sequence[str] | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "V29__ingest_role.sql"


def upgrade() -> None:
    exec_sql_file(_SQL_FILE)


def downgrade() -> None:
    raise NotImplementedError(
        "Migracije 'Kuda putujem' su jednosmerne. Vracanje unazad se radi rucno."
    )
