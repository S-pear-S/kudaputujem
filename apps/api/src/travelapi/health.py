"""`GET /health`: da li API radi i vidi bazu sa šemom. Za Docker i praćenje spolja.

Nije pod `/api`, pa ne ulazi u šemu ni u keš: odgovor iz keša bi sakrio da je baza pala. Broji se u
ograničenje zahteva kao i javne rute (`rate_limit.py`).
"""

from __future__ import annotations

import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from . import db

log = logging.getLogger(__name__)

router = APIRouter(include_in_schema=False)

#: Kraće od roka Docker provere, da odgovor stigne pre nego što ona odustane.
_TIMEOUT_SECONDS = 2


@router.get("/health")
def health() -> JSONResponse:
    try:
        with db.public_transaction(_TIMEOUT_SECONDS) as conn:
            conn.execute("SELECT version FROM data_version").fetchone()
    except Exception:
        # Razlog ide samo u log: može da nosi adresu baze.
        log.exception("Provera zdravlja: baza ne odgovara")
        return JSONResponse({"status": "baza ne odgovara"}, status_code=503)
    return JSONResponse({"status": "ok"})
