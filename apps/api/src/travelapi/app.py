"""FastAPI aplikacija — ADR 0001 korak 4.

Entry point za uvicorn: `uvicorn travelapi.app:app`.
"""

from __future__ import annotations

import hmac
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from travelcore import safe_logging

from . import db, error_reporting
from .click.router import router as click_router
from .config import settings
from .crawl.router import router as crawl_router
from .errors import register_exception_handlers
from .geo.router import router as geo_router
from .health import router as health_router
from .http_security import BodyLimitMiddleware, SecurityHeadersMiddleware
from .ingest.router import router as ingest_router
from .log_privacy import hide_client_addresses
from .offer.router import router as offer_router
from .offer.sitemap import router as sitemap_router
from .rate_limit import RateLimitMiddleware
from .search.router import router as search_router
from .warmup import background_warm_up

log = logging.getLogger(__name__)


class ApiKeyMiddleware(BaseHTTPMiddleware):
    """Štiti `/internal/` i `/admin/` `X-Api-Key` zaglavljem.

    Namerno nije pun auth sistem: dva statička ključa, dve zone (§8 pravilo 16 — namerno
    odvojeni, skreper koji procuri ne sme da briše agencije). Poređenje ide preko
    `hmac.compare_digest` (konstantno u vremenu) — obično poređenje stringa curi
    informaciju o tome koliko se prvih karaktera poklapa.
    """

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        path = request.url.path
        if path.startswith("/internal"):
            zone, expected = "internal", settings.ingest_api_key
        elif path.startswith("/admin"):
            zone, expected = "admin", settings.admin_api_key
        else:
            return await call_next(request)

        provided = request.headers.get("x-api-key", "")
        # Kao bajtovi: string sa slovom van ASCII diže izuzetak, pa bi odgovor bio 500.
        if not hmac.compare_digest(provided.encode(), expected.encode()):
            # Ne logujemo ključ, deo ključa ni adresu klijenta.
            log.warning("Odbijen pristup zoni %s za %s", zone, path)
            return JSONResponse(
                status_code=401,
                content={"error": "Neispravan ili nedostajući X-Api-Key", "zone": zone},
            )

        # Upis ponuda, krugova i stanja izvora radi samo poseban korisnik baze (bezbednost-v2 B1).
        # Kurs ne upisuje: to radi samo vlasnik baze (`pricing/nbs.py`).
        with db.ingest_role():
            return await call_next(request)


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    if settings.is_public:
        db.require_limited_user()
    with background_warm_up():
        yield


def create_app() -> FastAPI:
    settings.require_strong_keys()
    safe_logging.install()
    hide_client_addresses()
    error_reporting.install()
    # Šema nabraja i `/internal/*`, pa je na javnom sajtu nema.
    has_docs = not settings.is_public
    app = FastAPI(
        title="Kuda putujem API",
        lifespan=_lifespan,
        openapi_url="/openapi.json" if has_docs else None,  # bez nje nema ni /docs ni /redoc
    )
    register_exception_handlers(app)
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(ApiKeyMiddleware)
    app.add_middleware(RateLimitMiddleware)
    # Kasnije dodat je spoljašnji: i odgovor 429 mora da nosi CORS zaglavlja, inače
    # browser umesto njega prijavi mrežnu grešku. Preflight zato ne troši ograničenje.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_methods=["GET"],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.include_router(crawl_router)
    app.include_router(ingest_router)
    app.include_router(search_router)
    app.include_router(geo_router)
    app.include_router(offer_router)
    app.include_router(sitemap_router)
    app.include_router(click_router)
    app.include_router(health_router)
    return app


app = create_app()
