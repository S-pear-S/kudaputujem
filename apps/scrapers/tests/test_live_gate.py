"""Brana živog skrepovanja: `run` ne kreće bez stvarnog kontakta u User-Agent-u."""

from __future__ import annotations

from typing import NoReturn

import pytest
from typer.testing import CliRunner

from travelscrape import cli
from travelscrape.core.fetch import HttpFetcher
from travelscrape.core.ingest import IngestClient
from travelscrape.core.settings import Settings

_CONTACT = "bot@agregator-proba.rs"


class _Reached(BaseException):
    """Runa je stigla do mreže. Nije `Exception`, da je pipeline ne bi progutao."""


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def reached(*args: object, **kwargs: object) -> NoReturn:
        raise _Reached

    monkeypatch.setattr(IngestClient, "start_run", reached)
    monkeypatch.setattr(HttpFetcher, "__aenter__", reached)
    monkeypatch.setattr(HttpFetcher, "get", reached)
    monkeypatch.delenv("SCRAPER_CONTACT_EMAIL", raising=False)


def _run(monkeypatch: pytest.MonkeyPatch, contact: str | None, *flags: str) -> tuple[int, str]:
    monkeypatch.setattr(cli, "settings", Settings(_env_file=None, contact_email=contact))
    result = CliRunner().invoke(cli.app, ["run", "soleazur-grcka", *flags])
    if isinstance(result.exception, _Reached):
        raise result.exception
    return result.exit_code, " ".join(result.output.split())


def test_podrazumevano_nema_kontakta() -> None:
    assert Settings(_env_file=None).contact_email is None


@pytest.mark.parametrize("flags", [[], ["--dry-run"], ["--force", "--no-robots"]])
def test_bez_kontakta_runa_ne_krece(monkeypatch: pytest.MonkeyPatch, flags: list[str]) -> None:
    """`--dry-run` samo ne upisuje u bazu, a sajt stvarno obilazi. Zato važi i za njega."""
    exit_code, output = _run(monkeypatch, None, *flags)
    assert exit_code == 1
    assert "SCRAPER_CONTACT_EMAIL" in output
    assert "User-Agent" in output


@pytest.mark.parametrize(
    "contact",
    [
        "kontakt@kudaputujem.rs",
        " Kontakt@KudaPutujem.rs ",
        "drugi@kudaputujem.rs",
        "bot@mail.kudaputujem.rs",
    ],
)
def test_adresa_na_nepotvrdjenom_domenu_se_ne_prihvata(
    monkeypatch: pytest.MonkeyPatch, contact: str
) -> None:
    exit_code, output = _run(monkeypatch, contact)
    assert exit_code == 1
    assert "domen kudaputujem.rs nije potvrđen" in output


@pytest.mark.parametrize(
    "contact",
    ["", "   ", "nije-adresa", "a@b", "bot@example.com", "a@b.rs; Bot/2", "a@b.rs\r\nX-Evil: 1"],
)
def test_neispravna_adresa_se_ne_prihvata(monkeypatch: pytest.MonkeyPatch, contact: str) -> None:
    assert _run(monkeypatch, contact)[0] == 1


def test_sa_stvarnim_kontaktom_runa_krece(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(_Reached):
        _run(monkeypatch, _CONTACT)


@pytest.mark.asyncio
async def test_user_agent_nosi_podeseni_kontakt(monkeypatch: pytest.MonkeyPatch) -> None:
    """Brana nema smisla ako sajt i dalje vidi adresu koja ne postoji."""
    monkeypatch.undo()
    cfg = Settings(_env_file=None, contact_email=_CONTACT)
    async with HttpFetcher(allowed_domains=None, settings=cfg) as fetcher:
        assert fetcher._client is not None
        user_agent = fetcher._client.headers["User-Agent"]
    assert user_agent == f"KudaPutujemBot/0.1 (+https://kudaputujem.rs/bot; {_CONTACT})"
