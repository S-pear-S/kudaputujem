"""Uzbuna kad izvor ne radi kako treba (`docs/design/osvezavanje-v1.md`, odeljak 5.1).

Poruka se šalje samo kad se stanje izvora promeni, i kad izvor ponovo proradi. Poslednje javljeno
stanje stoji u `source.alert_state`, pa ni ponovno pokretanje API-ja ne šalje istu uzbunu.

Jedini kanal je za sada log. Mejl se dodaje kao nova funkcija u `_CHANNELS` i nova vrednost u
`settings.alert_channel`; ostatak modula se ne menja.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from travelcore.enums import SourceHealth

from . import db
from .config import settings
from .crawl.health import SourceState, describe, local_time, source_state

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Alert:
    subject: str
    body: str
    is_problem: bool = True


def _to_log(alert: Alert) -> None:
    # Uvicorn ne podešava naš log, pa se ispod WARNING ništa ne ispisuje.
    level, label = (logging.ERROR, "UZBUNA") if alert.is_problem else (logging.WARNING, "JAVLJANJE")
    log.log(level, "%s: %s | %s", label, alert.subject, alert.body.replace("\n", " | "))


_CHANNELS: dict[str, Callable[[Alert], None]] = {"log": _to_log}


def notify(source_id: int) -> None:
    """Šalje uzbunu za izvor ako je njegovo stanje novo. Kvar uzbune ne obara krug."""
    try:
        _notify(source_id)
    except Exception:
        log.exception("Uzbuna za izvor %d nije poslata", source_id)


def notify_all() -> None:
    with db.transaction() as conn:
        ids = [row["id"] for row in conn.execute("SELECT id FROM source ORDER BY slug")]
    for source_id in ids:
        notify(source_id)


def send_daily_summary(states: list[SourceState]) -> None:
    """Stanje svih izvora, na kraju dnevnog kruga. Ide i kad je sve u redu: ako zbir ne stigne,
    nešto ne radi. Kvar slanja ne obara dnevni krug."""
    sick = sum(bool(state.problems) for state in states)
    subject = f"Dnevni zbir: izvora {len(states)}, sa problemom {sick}"
    body = "\n".join(line.strip() for state in states for line in describe(state))
    try:
        _CHANNELS[settings.alert_channel](Alert(subject, body, is_problem=False))
    except Exception:
        log.exception("Dnevni zbir nije poslat")


def _notify(source_id: int) -> None:
    """Stanje se pamti u istoj transakciji: ako slanje ne uspe, pokušava se ponovo sledeći put."""
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT alert_state FROM source WHERE id = %(id)s FOR UPDATE", {"id": source_id}
        ).fetchone()
        if row is None:
            return
        state = source_state(conn, source_id, datetime.now(UTC))
        before, now = row["alert_state"], _fingerprint(state)
        if now == before:
            return
        conn.execute(
            "UPDATE source SET alert_state = %(state)s WHERE id = %(id)s",
            {"id": source_id, "state": now},
        )
        if now is not None:
            _CHANNELS[settings.alert_channel](_problem(state))
        elif state.health is SourceHealth.OK:  # isključen izvor se ne javlja kao popravljen
            _CHANNELS[settings.alert_channel](_recovered(state))


def _fingerprint(state: SourceState) -> str | None:
    """Po vrsti problema, bez brojeva: "47 h" i "48 h" su ista uzbuna."""
    if not state.problems:
        return None
    codes = sorted(f"{p.code.value}{p.times if p.times > 1 else ''}" for p in state.problems)
    return ":".join([state.health.value, *codes])


def _problem(state: SourceState) -> Alert:
    lines = [f"{p.text} (od {local_time(p.since)})" for p in state.problems]
    lines.append(f"poslednji dobar krug: {local_time(state.last_success_at)}")
    lines.append("provera: python -m travelapi.crawl.health")
    return Alert(f"Izvor {state.slug}: {state.health.value}", "\n".join(lines))


def _recovered(state: SourceState) -> Alert:
    body = f"poslednji dobar krug: {local_time(state.last_success_at)}"
    return Alert(f"Ponovo radi izvor {state.slug}", body, is_problem=False)
