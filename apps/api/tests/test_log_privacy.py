"""IP adresa posetioca ne sme u log (odluka 19.12.2026), ni na jednoj ruti."""

from __future__ import annotations

import base64
import logging
import socket
import threading
import time
from collections.abc import Iterator

import httpx
import pytest
import uvicorn

_VISITOR = "203.0.113.77"


class _Lines(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


@pytest.fixture
def log() -> Iterator[list[str]]:
    handler = _Lines()
    # Uvicorn na nivou DEBUG ispisuje i sva zaglavlja; to se ne uključuje u radu.
    names = {
        "uvicorn.access": logging.INFO,
        "uvicorn.error": logging.INFO,
        "travelapi": logging.DEBUG,
    }
    before = {name: logging.getLogger(name).level for name in names}
    for name, level in names.items():
        logging.getLogger(name).addHandler(handler)
        logging.getLogger(name).setLevel(level)
    yield handler.lines
    for name, level in before.items():
        logging.getLogger(name).removeHandler(handler)
        logging.getLogger(name).setLevel(level)


@pytest.fixture
def server() -> Iterator[str]:
    """Pravi uvicorn: zapis o zahtevu pravi on, a ne aplikacija."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config("travelapi.app:app", log_config=None))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive()
        time.sleep(0.02)
    yield f"127.0.0.1:{sock.getsockname()[1]}"
    server.should_exit = True
    thread.join(10)


def test_ip_adresa_nije_u_logu(
    server: str, log: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from travelapi.config import settings

    # Tri zahteva uz ograničenje 1: jedan se odbija i kad se minut prelomi između njih.
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 1)
    headers = {"X-Forwarded-For": _VISITOR}
    for path in ("/go/0", "/api/search?adults=0", "/api/search?adults=0", "/internal/runs"):
        httpx.get(f"http://{server}{path}", headers=headers)
    nonce = base64.b64encode(bytes(16)).decode()
    with socket.create_connection(server.split(":")) as ws:  # type: ignore[arg-type]
        ws.sendall(
            f"GET /ws HTTP/1.1\r\nHost: {server}\r\nX-Forwarded-For: {_VISITOR}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
            f"Sec-WebSocket-Key: {nonce}\r\n\r\n".encode()
        )
        ws.recv(100)

    text = "\n".join(log)
    assert '"GET /go/0 HTTP/1.1" 400' in text  # zahtev se i dalje beleži
    assert "WebSocket /ws" in text
    assert "Ograničenje zahteva" in text
    assert "Odbijen pristup" in text
    assert _VISITOR not in text
    assert "127.0.0.1:" not in text
