"""Ograničenje veličine tela zahteva i bezbednosna zaglavlja odgovora."""

from __future__ import annotations

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .config import settings
from .errors import PayloadTooLargeError, error_response

#: Swagger strana učitava skripte, a postoji samo kad sajt nije javan (`app.py`).
DOCS_PATHS = ("/docs", "/redoc")

_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Strict-Transport-Security": "max-age=31536000",
}
#: API vraća JSON i preusmeravanja, pa pregledač ne sme ništa da učita ni da ga ugradi u stranu.
_POLICY = "default-src 'none'; frame-ancestors 'none'"


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(_HEADERS)
                if scope["path"] not in DOCS_PATHS:
                    headers["Content-Security-Policy"] = _POLICY
            await send(message)

        await self._app(scope, receive, send_with_headers)


class BodyLimitMiddleware:
    """Telo se broji dok stiže, jer prijavljena dužina može da izostane ili da laže."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        limit = settings.max_request_bytes
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isascii() and declared.isdigit() and int(declared) > limit:
            await error_response(PayloadTooLargeError(), scope["path"])(scope, receive, send)
            return

        read = 0

        async def limited_receive() -> Message:
            nonlocal read
            message = await receive()
            read += len(message.get("body", b""))
            if read > limit:
                # FastAPI svaki drugi izuzetak pri čitanju tela pretvara u 400.
                raise HTTPException(PayloadTooLargeError.status_code)
            return message

        await self._app(scope, limited_receive, send)
