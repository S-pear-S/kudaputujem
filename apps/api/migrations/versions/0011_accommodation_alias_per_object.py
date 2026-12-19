"""accommodation_alias_per_object

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-19 00:00:00.000000

Izvrsava V11__accommodation_alias_per_object.sql doslovno preko sirovog DBAPI kursora (vidi
migrations/_raw_sql.py). U jedinstveni kljuc drugih imena smestaja ulazi i smestaj.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _raw_sql import exec_sql_file

# revision identifiers, used by Alembic.
revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "V11__accommodation_alias_per_object.sql"


def upgrade() -> None:
    exec_sql_file(_SQL_FILE)


def downgrade() -> None:
    raise NotImplementedError(
        "Migracije 'Kuda putujem' su jednosmerne. Vracanje unazad se radi rucno."
    )
