"""payable not stated

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-24 00:00:00.000000

Izvrsava V33__payable_not_stated.sql doslovno preko sirovog DBAPI kursora (vidi
migrations/_raw_sql.py). Doplata kojoj izvor ne kaze gde se placa.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _raw_sql import exec_sql_file

# revision identifiers, used by Alembic.
revision: str = "0033"
down_revision: str | Sequence[str] | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "V33__payable_not_stated.sql"


def upgrade() -> None:
    exec_sql_file(_SQL_FILE)


def downgrade() -> None:
    raise NotImplementedError(
        "Migracije 'Kuda putujem' su jednosmerne. Vracanje unazad se radi rucno."
    )
