"""source link domains

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-20 00:00:00.000000

Izvrsava V22__source_link_domains.sql doslovno preko sirovog DBAPI kursora (vidi
migrations/_raw_sql.py). Domeni na koje sme da vodi link ponude, po izvoru.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _raw_sql import exec_sql_file

# revision identifiers, used by Alembic.
revision: str = "0022"
down_revision: str | Sequence[str] | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "V22__source_link_domains.sql"


def upgrade() -> None:
    exec_sql_file(_SQL_FILE)


def downgrade() -> None:
    raise NotImplementedError(
        "Migracije 'Kuda putujem' su jednosmerne. Vracanje unazad se radi rucno."
    )
