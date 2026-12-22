"""Dimni test celog sistema: pravi API (uvicorn, port 8099) nad test bazom i pravi sajt
(`next start`, port 3055) iz poslednjeg `next build`. Jedinicni testovi weba rade nad lazanim
`fetch`-om, pa ne vide kvar izmedju API-ja i weba (ime polja, adresa, parametar).

Radi samo uz `SMOKE_WEB=1`, jer trazi izgradjen web i slobodne portove; pokrece ga korak `smoke`
u `scripts/check.sh`, posle koraka `build`. Ponuda je izmisljena i brise se posle testa.
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from travelcore.enums import ProductKind, TransportType
from travelcore.models import AccommodationIn, DepartureIn, IngestBatch, OfferIn, PriceIn

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = [
    pytest.mark.skipif(not DATABASE_URL, reason="nema DATABASE_URL"),
    pytest.mark.skipif(os.environ.get("SMOKE_WEB") != "1", reason="dimni test trazi SMOKE_WEB=1"),
]

_ROOT = Path(__file__).resolve().parents[3]
_WEB = _ROOT / "apps" / "web"
_API_PORT = 8099
_WEB_PORT = 3055
_API = f"http://127.0.0.1:{_API_PORT}"
_SITE = f"http://127.0.0.1:{_WEB_PORT}"
_PUBLIC = "https://primer.rs"  # SITE_URL sajta; adrese iz mape se citaju sa _SITE
_SLUG = "soleazur-grcka"
_START = date(2097, 7, 1)
_TITLE = "Dimni test, Hanioti"


def _port_is_free(port: int) -> bool:
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) != 0


def _get(url: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return int(response.status), response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", errors="replace")


def _wait_until_up(url: str, process: subprocess.Popen[bytes], name: str) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if process.poll() is not None:
            pytest.fail(f"{name} se ugasio pri pokretanju (kod {process.returncode})")
        try:
            urllib.request.urlopen(url, timeout=2).close()
            return
        except urllib.error.HTTPError:
            return  # odgovara, makar i greskom
        except OSError:
            time.sleep(0.5)
    pytest.fail(f"{name} se nije javio za 60 s na {url}")


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Gasi pokrenut proces i njegovu decu (next pravi radnike)."""
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        process.terminate()
    process.wait(timeout=30)


@pytest.fixture
def client() -> Iterator[TestClient]:
    from travelapi.app import app
    from travelapi.config import settings

    yield TestClient(app, headers={"X-Api-Key": settings.ingest_api_key})


@pytest.fixture
def offer_id(client: TestClient) -> int:
    offer = OfferIn(
        source_slug=_SLUG,
        external_id="dimni-1",
        product_kind=ProductKind.PACKAGE,
        title=_TITLE,
        url="https://soleazur.rs/dimni/1",
        destination_raw="Hanioti",
        accommodation=AccommodationIn(name="Vila Dimnog Testa", stars=3),
        departures=[
            DepartureIn(
                start_date=_START,
                end_date=_START + timedelta(days=10),
                transport_type=TransportType.BUS,
                prices=[PriceIn(room_code="1/2", amount=Decimal("123"))],
            )
        ],
    )
    run_id = client.post("/internal/runs", json={"source_slug": _SLUG}).json()["run_id"]
    batch = IngestBatch(run_id=run_id, source_slug=_SLUG, offers=[offer])
    result = client.post("/internal/ingest/offers", json=batch.model_dump(mode="json"))
    assert result.json()["failed"] == 0, result.text
    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL) as conn:
        row = conn.execute("SELECT id FROM offer WHERE external_id = 'dimni-1'").fetchone()
    if row is None:
        pytest.fail("ponuda nije upisana")
    return int(row[0])


@pytest.fixture
def running_site(offer_id: int) -> Iterator[None]:
    if not (_WEB / ".next" / "BUILD_ID").exists():
        pytest.fail("nema izgradnje weba: prvo `npm run build` u apps/web (korak build)")
    busy = [port for port in (_API_PORT, _WEB_PORT) if not _port_is_free(port)]
    if busy:
        pytest.fail(f"port zauzet: {busy}; dimni test ne gasi tudje programe")
    node = shutil.which("node")
    if node is None:
        pytest.fail("node nije na PATH-u")
    from travelapi.config import settings

    api_env = {
        **os.environ,
        # Korisnik API-ja iz conftest-a (`database_user`): kao na javnom sajtu, bez prava nad semom.
        "DATABASE_URL": settings.database_url,
        "RESPONSE_CACHE_SECONDS": "0",
        "API_RATE_LIMIT_PER_MINUTE": "100000",
        "SENTRY_DSN": "",
    }
    web_env = {
        **os.environ,
        "API_BASE_URL": _API,
        "SITE_URL": _PUBLIC,
        "NODE_ENV": "production",
        "PORT": str(_WEB_PORT),
    }
    api = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "travelapi.app:app",
            "--port",
            str(_API_PORT),
            "--no-access-log",
        ],
        cwd=_ROOT / "apps" / "api",
        env=api_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    web = subprocess.Popen(
        [node, "node_modules/next/dist/bin/next", "start", "-p", str(_WEB_PORT), "-H", "127.0.0.1"],
        cwd=_WEB,
        env=web_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_until_up(f"{_API}/api/destinations", api, "API")
        _wait_until_up(f"{_SITE}/robots.txt", web, "sajt")
        yield
    finally:
        _stop(web)
        _stop(api)


def _from_database(offer_id: int) -> tuple[str, str]:
    """Slug ponude i cena za dvoje odraslih iz indeksa cena, mimo API-ja."""
    assert DATABASE_URL is not None
    with psycopg.connect(DATABASE_URL) as conn:
        row = conn.execute(
            """
            SELECT o.slug, i.total_amount, i.currency
            FROM offer o JOIN departure_price_index i ON i.offer_id = o.id
            WHERE o.id = %s AND i.pax = 2
            """,
            (offer_id,),
        ).fetchone()
    if row is None:
        pytest.fail("nema cene za dvoje u indeksu")
    slug, total, currency = row
    assert currency == "EUR", currency  # sajt bez izbora valute prikazuje evre
    return str(slug), f"{total:.2f}"


def _shown(amount: str) -> str:
    """Iznos kako ga sajt ispisuje (sr-Latn-RS, bez decimala kad su nule), npr. "246 €"."""
    value = Decimal(amount)
    whole = value == value.to_integral_value()
    text = f"{value:,.0f}" if whole else f"{value:,.2f}"
    return text.replace(",", " ").replace(".", ",").replace(" ", ".") + "\u00a0€"


@pytest.mark.usefixtures("running_site")
def test_sajt_i_api_rade_zajedno_nad_bazom(offer_id: int) -> None:
    slug, total = _from_database(offer_id)
    offer_path = f"/ponuda/{offer_id}-{slug}"

    # Mapa sajta: svaka adresa u njoj se otvara, a nasa ponuda je u njoj.
    status, sitemap = _get(f"{_SITE}/sitemap.xml")
    assert status == 200, sitemap[:300]
    urls = re.findall(r"<loc>([^<]+)</loc>", sitemap)
    assert f"{_PUBLIC}{offer_path}" in urls
    assert f"{_PUBLIC}/pretraga?destinationSlug=hanioti" in [u.replace("&amp;", "&") for u in urls]
    for url in urls:
        path = url.replace("&amp;", "&").removeprefix(_PUBLIC)
        status, _ = _get(f"{_SITE}{path}")
        assert status == 200, f"{path} iz mape sajta: {status}"

    # Pretraga sa filterima nosi ponudu i cenu iz baze.
    status, page = _get(
        f"{_SITE}/pretraga?destinationSlug=hanioti&adults=2&transportMode=AGENCY"
        f"&nightsMin=10&priceMax=100000&sortBy=PRICE"
    )
    assert status == 200, page[:300]
    assert f'href="{offer_path}' in page, "na pretrazi nema linka ka ponudi"
    assert _shown(total) in page, f"na pretrazi nema cene {_shown(total)}"

    # Strana ponude: ista cena u tekstu i u strukturiranim podacima.
    status, page = _get(f"{_SITE}{offer_path}?adults=2")
    assert status == 200, page[:300]
    assert _shown(total) in page, f"na ponudi nema cene {_shown(total)}"
    assert f'"lowPrice":"{total}"' in page
