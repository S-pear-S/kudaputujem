"""IP adresa posetioca se ne piše u log.

Zapis o svakom zahtevu pravi uvicorn, pa se adresa uklanja iz njegovih zapisa pre ispisa.
Adresa tako ne stiže ni u fajl ni u alat koji log čita.
"""

from __future__ import annotations

import logging


class _HideClient(logging.Filter):
    """Uvicorn zapise o zahtevu i WebSocket vezi počinje adresom: `%s - "..."`. Broj argumenata
    ostaje isti, jer ih njegov formater raspakuje."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and str(record.msg).startswith('%s - "'):
            record.args = ("-", *record.args[1:])
        return True


def hide_client_addresses() -> None:
    """Poziva se kad nastaje aplikacija, posle uvicorn-ovog podešavanja loga."""
    for name in ("uvicorn.access", "uvicorn.error"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, _HideClient) for f in logger.filters):
            logger.addFilter(_HideClient())
