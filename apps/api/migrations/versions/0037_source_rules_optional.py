"""source rules optional

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-24 00:00:00.000000

Izvrsava V37__source_rules_optional.sql doslovno preko sirovog DBAPI kursora (vidi
migrations/_raw_sql.py). Izvor se ukljucuje i bez pravila za uzrast i
bez najmanjeg broja ponuda.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _raw_sql import exec_sql_file

# revision identifiers, used by Alembic.
revision: str = "0037"
down_revision: str | Sequence[str] | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "V37__source_rules_optional.sql"


def upgrade() -> None:
    exec_sql_file(_SQL_FILE)


def downgrade() -> None:
    raise NotImplementedError(
        "Migracije 'Kuda putujem' su jednosmerne. Vracanje unazad se radi rucno."
    )
