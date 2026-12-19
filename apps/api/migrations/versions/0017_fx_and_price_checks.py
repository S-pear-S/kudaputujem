"""fx and price checks

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-19 00:00:00.000000

Izvrsava V17__fx_and_price_checks.sql doslovno preko sirovog DBAPI kursora (vidi
migrations/_raw_sql.py). Cuva kurs kojim je cena preracunata i odbija neispravne cene i termine.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _raw_sql import exec_sql_file

# revision identifiers, used by Alembic.
revision: str = "0017"
down_revision: str | Sequence[str] | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "V17__fx_and_price_checks.sql"


def upgrade() -> None:
    exec_sql_file(_SQL_FILE)


def downgrade() -> None:
    raise NotImplementedError(
        "Migracije 'Kuda putujem' su jednosmerne. Vracanje unazad se radi rucno."
    )
