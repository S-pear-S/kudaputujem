"""Šta izlazi sa servera kad je zadat `SENTRY_DSN`: čita se ono što je zaista poslato."""

from __future__ import annotations

import gzip
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import httpx
import pytest
import sentry_sdk
import uvicorn
from fastapi import FastAPI
from starlette.requests import Request

from travelapi import error_reporting
from travelapi.app import create_app
from travelapi.config import Settings, settings

_PERSONAL = {
    "ip": "203.0.113.77",
    "ipv6": "2001:db8::77",
    "cookie": "kolacic-posetioca",
    "body": "telo-zahteva",
    "query": "upit-posetioca",
    "email": "posetilac@primer.rs",
    "agent": "Pregledac/1.0",
    "header": "tajno-zaglavlje",
}
_KEY = "kljuc-za-upis-" + "k" * 32
_PASSWORD = "lozinka-baze"


class _Sink:
    """Umesto Sentry-ja: pamti sve što stigne, i zaglavlja i telo."""

    def __init__(self) -> None:
        self.received: list[tuple[str, bytes]] = []
        sink = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                if self.headers["Content-Encoding"] == "gzip":
                    body = gzip.decompress(body)
                sink.received.append((str(self.headers), body))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *_: Any) -> None:
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.dsn = f"http://javni@127.0.0.1:{self.server.server_port}/1"

    def events(self) -> list[dict[str, Any]]:
        sentry_sdk.flush(5)
        return [json.loads(body.splitlines()[2]) for _, body in self.received]


@pytest.fixture
def sink() -> Iterator[_Sink]:
    sink = _Sink()
    thread = threading.Thread(target=sink.server.serve_forever, daemon=True)
    thread.start()
    yield sink
    sentry_sdk.get_client().close(timeout=1)
    sentry_sdk.get_global_scope().set_client(None)
    sink.server.shutdown()
    sink.server.server_close()


def _config(dsn: str) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        sentry_dsn=dsn,
        ingest_api_key=_KEY,
        database_url=f"postgresql://app:{_PASSWORD}@localhost:5432/kudaputujem",
    )


def _app_that_crashes() -> FastAPI:
    app = create_app()

    @app.post("/pada")
    async def crash(request: Request) -> None:
        body = await request.body()  # ostaje u promenljivoj, ne sme da izađe
        visitor = request.headers["x-forwarded-for"]
        raise RuntimeError(
            f"pada za {visitor}, [{_PERSONAL['ipv6']}]:443 i {_PERSONAL['email']} na"
            f" https://primer.rs/pretraga?ime={_PERSONAL['query']}"
            f" sa postgresql://app:{_PASSWORD}@baza i {_KEY}"
        ) from ValueError(f"{visitor}: {len(body)} bajtova")

    return app


def _crash(app: FastAPI) -> httpx.Response:
    """Kroz pravi uvicorn, jer i on grešku upisuje u log."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, lifespan="off"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive()
        time.sleep(0.02)
    response = httpx.post(
        f"http://127.0.0.1:{sock.getsockname()[1]}/pada?ime={_PERSONAL['query']}",
        content=_PERSONAL["body"],
        headers={
            "X-Forwarded-For": _PERSONAL["ip"],
            "Cookie": f"id={_PERSONAL['cookie']}",
            "User-Agent": _PERSONAL["agent"],
            "X-Api-Key": _PERSONAL["header"],
        },
    )
    server.should_exit = True
    thread.join(10)
    return response


def test_greska_stize_bez_licnih_podataka(sink: _Sink) -> None:
    app = _app_that_crashes()
    error_reporting.install(_config(sink.dsn))
    assert _crash(app).status_code == 500

    [event] = sink.events()  # log aplikacije i uvicorn vide istu grešku, šalje se jednom
    cause, error = event["exception"]["values"]
    assert (cause["type"], error["type"]) == ("ValueError", "RuntimeError")
    assert error["value"].startswith("pada za [sklonjeno], [[sklonjeno]]:443 i [sklonjeno] na")
    assert "https://primer.rs/pretraga?[sklonjeno]" in error["value"]
    last = error["stacktrace"]["frames"][-1]
    assert last["function"] == "crash"
    assert last["lineno"] > 0
    assert event["logentry"] == {"formatted": "Neočekivana greška na /pada"}
    assert event["environment"] == "development"
    allowed = {*error_reporting._EVENT, "logentry", "exception"}
    assert set(event) <= allowed

    sent = "".join(headers + body.decode() for headers, body in sink.received)
    for kind, value in {**_PERSONAL, "key": _KEY, "password": _PASSWORD}.items():
        assert value not in sent, kind


def test_zapis_bez_izuzetka_stize_bez_argumenata(sink: _Sink) -> None:
    error_reporting.install(_config(sink.dsn))
    log = logging.getLogger("travelapi.proba")
    log.warning("ovo se ne šalje")
    log.error("Izvor %s odbija %s", "primer", _PERSONAL["ip"], extra={"mejl": _PERSONAL["email"]})
    [event] = sink.events()
    assert event["logentry"] == {"formatted": "Izvor primer odbija [sklonjeno]"}
    assert event["logger"] == "travelapi.proba"
    assert _PERSONAL["email"] not in json.dumps(event)


def test_ako_ciscenje_pukne_ne_salje_se_nista(
    sink: _Sink, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any) -> str:
        raise RuntimeError("kvar u čišćenju")

    error_reporting.install(_config(sink.dsn))
    monkeypatch.setattr(error_reporting, "scrub", broken)
    logging.getLogger("travelapi.proba").error("greška")
    assert sink.events() == []


def test_bez_dsn_nista_se_ne_salje(sink: _Sink, monkeypatch: pytest.MonkeyPatch) -> None:
    # Biblioteka sama čita `SENTRY_DSN`, pa bi poziv bez provere ipak slao.
    monkeypatch.setenv("SENTRY_DSN", sink.dsn)
    error_reporting.install(_config(""))
    assert _crash(_app_that_crashes()).status_code == 500
    assert not sentry_sdk.get_client().is_active()
    assert sink.events() == []


def test_testovi_ne_salju_greske() -> None:
    assert settings.sentry_dsn == ""


def test_pokretanje_api_ja_ukljucuje_slanje(sink: _Sink) -> None:
    """U posebnom procesu, sa podešavanjem iz okruženja, kao na serveru."""
    code = "import logging, travelapi.app; logging.getLogger('proba').error('sa servera')"
    env = {**os.environ, "SENTRY_DSN": sink.dsn}
    subprocess.run([sys.executable, "-c", code], env=env, check=True, timeout=60)
    assert [event["logentry"]["formatted"] for event in sink.events()] == ["sa servera"]


def test_pokretanje_bez_zastarelih_podesavanja_i_bez_licnih_podataka(sink: _Sink) -> None:
    """`send_default_pii` je u sentry-sdk zastareo; bez njega biblioteka i dalje ne šalje lične
    podatke, a čistač događaja ostaje uključen."""
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        error_reporting.install(_config(sink.dsn))
    client = sentry_sdk.get_client()
    assert client.should_send_default_pii() is False
    assert client.options["data_collection"]["user_info"] is False
    assert client.options["event_scrubber"] is not None


def test_neispravan_dsn_obara_pokretanje() -> None:
    with pytest.raises(ValueError):
        error_reporting.install(_config("nije-adresa"))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("veza sa 10.0.0.7:5432 pukla", "veza sa [sklonjeno]:5432 pukla"),
        ("od ::1 i fe80::1.", "od [sklonjeno] i [sklonjeno]."),
        ("u 12:30:45, verzija 1.2.3", "u 12:30:45, verzija 1.2.3"),
        ("travelapi.search:run i Klasa::metod", "travelapi.search:run i Klasa::metod"),
        ("Da li radi? Ne.", "Da li radi? Ne."),
    ],
)
def test_sta_se_sklanja_iz_teksta(text: str, expected: str) -> None:
    assert error_reporting.scrub(text, []) == expected


def test_lozinka_korisnika_upisa_je_tajna() -> None:
    """I lozinka iz `INGEST_DATABASE_URL` se briše iz izveštaja (bezbednost-v2 B1)."""
    config = Settings(
        _env_file=None,  # type: ignore[call-arg]
        database_url=f"postgresql://kudaputujem_api:{_PASSWORD}@localhost/kudaputujem",
        ingest_database_url="postgresql://kudaputujem_ingest:lozinka-upisa@localhost/kudaputujem",
    )
    assert {_PASSWORD, "lozinka-upisa"} <= set(error_reporting._secrets(config))
