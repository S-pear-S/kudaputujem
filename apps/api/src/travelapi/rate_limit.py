"""Ograničenje broja zahteva po IP adresi za javne rute, `/api/*`, `/go/*` i `/health`.

OGRANIČENJA, prihvaćena za sada:

* Brojači su u memoriji procesa. Svaki uvicorn worker broji za sebe i restart ih briše.
  Za više procesa treba zajedničko skladište.
* Prozor je fiksan, pa na prelazu dva minuta kratkotrajno prođe do duplo više zahteva.

Adresa posetioca je `request.client`. `X-Forwarded-For` ovaj kod ne čita, jer ga svako može
izmisliti: čita ga uvicorn, i to samo na konekciji sa adrese iz `FORWARDED_ALLOW_IPS`
(podrazumevano 127.0.0.1). Tu moraju da budu web server, koji prosleđuje zaglavlje svog
posetioca, i proxy ispred API-ja. Bez njih posetioci dele jedno ograničenje.
"""

from __future__ import annotations

import logging
import math
import time
from collections import Counter
from collections.abc import Awaitable, Callable

from pydantic import TypeAdapter, ValidationError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from .config import settings
from .errors import RateLimitError, error_response
from .visitor import visitor_key

log = logging.getLogger(__name__)

_WINDOW_SECONDS = 60


class FixedWindowLimiter:
    """Brojači žive samo do kraja prozora, pa memorija ne raste sa brojem adresa."""

    def __init__(self) -> None:
        self._window = -1
        self._counts: Counter[str] = Counter()

    def retry_after(self, key: str, limit: int, now: float) -> int | None:
        """Broji zahtev. `None` ako je dozvoljen, inače broj sekundi do novog prozora."""
        window = int(now // _WINDOW_SECONDS)
        if window != self._window:
            self._window = window
            self._counts.clear()
        self._counts[key] += 1
        if self._counts[key] <= limit:
            return None
        return math.ceil((window + 1) * _WINDOW_SECONDS - now)

    def reset(self) -> None:
        self._counts.clear()


limiter = FixedWindowLimiter()

_PARTY_PATHS = ("/api/search", "/api/offers/", "/api/compare")
#: Uvek u strožem ograničenju, i bez dece i soba: jedan zahtev za predloge uz prazan rezultat
#: pokreće i do sedam pretraga (ZADATAK 128, PORUKA 112).
_ALWAYS_PARTY_PATHS = ("/api/search/suggestions",)


#: Broj dece se čita kao u `PartyParams` (blago: "00", "+0" i " 0" su nula).
_COUNT = TypeAdapter(int)


def _has_children(value: str) -> bool:
    """`children` uključuje solver osim kad je prazan ili nula; neispravan se broji."""
    if not value.strip():
        return False
    try:
        return _COUNT.validate_python(value) != 0
    except ValidationError:
        return True


def _is_party(request: Request) -> bool:
    """Zahtev za koji radi solver: sa decom (uzrastom ili brojem) ili sa zadatim brojem soba
    (`PartyParams.has_party`), i svaki zahtev za predloge (`_ALWAYS_PARTY_PATHS`). Neispravna
    vrednost se broji isto, jer se broji pre provere.
    Test `test_ogranicenje_sastava_zna_sva_polja_koja_ukljucuju_solver` pada kad `PartyParams`
    dobije polje koje ovde nije razvrstano."""
    if request.url.path.startswith(_ALWAYS_PARTY_PATHS):
        return True
    if not request.url.path.startswith(_PARTY_PATHS):
        return False
    query = request.query_params
    return (
        any(query.getlist("childAges"))
        or any(_has_children(value) for value in query.getlist("children"))
        or any(query.getlist("rooms"))
    )


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        path = request.url.path
        if not path.startswith(("/api/", "/go/")) and path != "/health":
            return await call_next(request)

        client = visitor_key(request.client.host) if request.client else "?"
        now = time.monotonic()
        wait = limiter.retry_after(client, settings.api_rate_limit_per_minute, now)
        if wait is None and _is_party(request):
            wait = limiter.retry_after(
                f"sastav {client}", settings.api_party_rate_limit_per_minute, now
            )
        if wait is None:
            return await call_next(request)

        log.debug("Ograničenje zahteva na %s", path)
        response = error_response(RateLimitError(), path)
        response.headers["Retry-After"] = str(wait)
        return response
