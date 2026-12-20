"""Brana živog skrepovanja: nijedna komanda ne šalje zahtev bez kontakta i potvrđenog domena."""

from __future__ import annotations

from pathlib import Path
from typing import NoReturn

import httpx
import pytest
from typer.testing import CliRunner

from travelscrape import cli
from travelscrape.core import contact as gate
from travelscrape.core.fetch import HttpFetcher
from travelscrape.core.ingest import IngestClient
from travelscrape.core.settings import Settings

_CONTACT = "kontakt@kudaputujem.rs"

_COMMANDS = [
    pytest.param(["run", "soleazur-grcka"], id="run"),
    pytest.param(["daily"], id="daily"),
    pytest.param(["snapshot", "https://primer-agencije.rs/ponuda"], id="snapshot"),
    pytest.param(["recon", "primer", "https://primer-agencije.rs"], id="recon"),
]
_every_command = pytest.mark.parametrize("command", _COMMANDS)


class _Reached(BaseException):
    """Runa je stigla do mreže. Nije `Exception`, da je pipeline ne bi progutao."""


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def reached(*args: object, **kwargs: object) -> NoReturn:
        raise _Reached

    monkeypatch.setattr(IngestClient, "start_run", reached)
    monkeypatch.setattr(IngestClient, "enabled_sources", reached)
    monkeypatch.setattr(httpx.AsyncClient, "send", reached)
    monkeypatch.delenv("SCRAPER_CONTACT_EMAIL", raising=False)
    monkeypatch.chdir(tmp_path)  # `recon` upisuje fajl


@pytest.fixture
def domain_confirmed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gate, "PROJECT_DOMAIN_CONFIRMED", True)


def _invoke(
    monkeypatch: pytest.MonkeyPatch, contact: str | None, command: list[str]
) -> tuple[int, str]:
    monkeypatch.setattr(cli, "settings", Settings(_env_file=None, contact_email=contact))
    result = CliRunner().invoke(cli.app, command)
    if isinstance(result.exception, _Reached):
        raise result.exception
    return result.exit_code, " ".join(result.output.split())


def test_podrazumevano_je_zatvorena() -> None:
    assert Settings(_env_file=None).contact_email is None
    assert gate.PROJECT_DOMAIN_CONFIRMED is False


@_every_command
@pytest.mark.usefixtures("domain_confirmed")
def test_bez_kontakta_nista_ne_krece(monkeypatch: pytest.MonkeyPatch, command: list[str]) -> None:
    exit_code, output = _invoke(monkeypatch, None, command)
    assert exit_code == 1
    assert "SCRAPER_CONTACT_EMAIL" in output
    assert "User-Agent" in output


@pytest.mark.parametrize("flag", ["--dry-run", "--force"])
def test_opcije_ne_zaobilaze_branu(monkeypatch: pytest.MonkeyPatch, flag: str) -> None:
    """`--dry-run` samo ne upisuje u bazu, a sajt stvarno obilazi. Zato važi i za njega."""
    assert _invoke(monkeypatch, None, ["run", "soleazur-grcka", flag])[0] == 1


@_every_command
@pytest.mark.parametrize(
    "contact", ["agregator.proba@gmail.com", _CONTACT, " Kontakt@KudaPutujem.rs "]
)
def test_bez_potvrdjenog_domena_nista_ne_krece(
    monkeypatch: pytest.MonkeyPatch, contact: str, command: list[str]
) -> None:
    """Ispravna adresa nije dovoljna, ni kad je na drugom domenu: User-Agent nosi i naš link."""
    exit_code, output = _invoke(monkeypatch, contact, command)
    assert exit_code == 1
    assert "domen kudaputujem.rs nije potvrđen" in output


@pytest.mark.usefixtures("domain_confirmed")
@pytest.mark.parametrize(
    "contact",
    ["", "   ", "nije-adresa", "a@b", "bot@example.com", "a@b.rs; Bot/2", "a@b.rs\r\nX-Evil: 1"],
)
def test_neispravna_adresa_se_ne_prihvata(monkeypatch: pytest.MonkeyPatch, contact: str) -> None:
    assert _invoke(monkeypatch, contact, ["run", "soleazur-grcka"])[0] == 1


@_every_command
@pytest.mark.usefixtures("domain_confirmed")
def test_sa_oba_uslova_komanda_krece(monkeypatch: pytest.MonkeyPatch, command: list[str]) -> None:
    with pytest.raises(_Reached):
        _invoke(monkeypatch, _CONTACT, command)


@_every_command
def test_provera_robots_se_ne_moze_iskljuciti(
    monkeypatch: pytest.MonkeyPatch, command: list[str]
) -> None:
    exit_code, _ = _invoke(monkeypatch, None, [*command, "--no-robots"])
    assert exit_code == 2  # nepoznata opcija


@pytest.mark.usefixtures("domain_confirmed")
@pytest.mark.parametrize(
    ("robots", "fetched"),
    [
        pytest.param((200, "User-agent: *\nDisallow: /"), ["/robots.txt"], id="zabranjen"),
        pytest.param((503, ""), ["/robots.txt"], id="nedostupan"),
        pytest.param(
            (200, "User-agent: *\nDisallow: /sitemap.xml"), ["/robots.txt", "/"], id="delimicno"
        ),
        pytest.param((404, ""), ["/robots.txt", "/sitemap.xml", "/"], id="ne postoji"),
    ],
)
def test_recon_postuje_robots(
    monkeypatch: pytest.MonkeyPatch, robots: tuple[int, str], fetched: list[str]
) -> None:
    paths: list[str] = []

    async def send(
        client: httpx.AsyncClient, request: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        paths.append(request.url.path)
        status, text = robots if request.url.path == "/robots.txt" else (200, "<html></html>")
        return httpx.Response(status, text=text, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    cfg = Settings(_env_file=None, contact_email=_CONTACT, min_request_delay_s=0)
    monkeypatch.setattr(cli, "settings", cfg)
    result = CliRunner().invoke(cli.app, ["recon", "primer", "https://primer-agencije.rs"])
    assert result.exit_code == 0, result.output
    assert paths == fetched
    report = Path("docs/recon/primer.md").read_text(encoding="utf-8")
    assert robots[1] in report


@pytest.mark.asyncio
@pytest.mark.usefixtures("domain_confirmed")
async def test_user_agent_nosi_podeseni_kontakt() -> None:
    """Brana nema smisla ako sajt i dalje vidi adresu koja ne postoji."""
    cfg = Settings(_env_file=None, contact_email="bot@agregator-proba.rs")
    async with HttpFetcher(allowed_domains=None, settings=cfg) as fetcher:
        assert fetcher._client is not None
        user_agent = fetcher._client.headers["User-Agent"]
    assert user_agent == "KudaPutujemBot/0.1 (+https://kudaputujem.rs/bot; bot@agregator-proba.rs)"
