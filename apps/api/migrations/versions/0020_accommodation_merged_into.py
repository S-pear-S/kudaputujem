"""accommodation merged into

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-20 00:00:00.000000

Izvrsava V20__accommodation_merged_into.sql doslovno preko sirovog DBAPI kursora (vidi
migrations/_raw_sql.py). Stari link vodi na smestaj u koji je spojen.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _raw_sql import exec_sql_file

# revision identifiers, used by Alembic.
revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "V20__accommodation_merged_into.sql"


def upgrade() -> None:
    exec_sql_file(_SQL_FILE)


def downgrade() -> None:
    raise NotImplementedError(
        "Migracije 'Kuda putujem' su jednosmerne. Vracanje unazad se radi rucno."
    )
