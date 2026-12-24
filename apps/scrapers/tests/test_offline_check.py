"""`travelscrape check`: šta adapter čita sa sačuvanih strana, bez mreže i bez baze."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from travelscrape.cli import app
from travelscrape.core import registry
from travelscrape.offline_check import Report, check

FIXTURES = Path(__file__).parent / "fixtures"
_SOLEAZUR_FILE = FIXTURES / "soleazur" / "display_prices.html"
SOLEAZUR = _SOLEAZUR_FILE.read_text(encoding="utf-8")
OKTOPOD = (FIXTURES / "oktopod" / "putovanje_vila_penny.html").read_text(encoding="utf-8")
_PRICES = "https://soleazur.rs/lm/display_prices.php"
_SITEMAP = "https://www.oktopod.rs/sitemap.xml"
_PENNY = "https://www.oktopod.rs/sr/putovanje/vila-penny/1"


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object) -> None:
        raise AssertionError("provera ide na mrežu")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refuse)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", refuse)


def _soleazur(old: str = "", new: str = "") -> Report:
    assert not old or SOLEAZUR.count(old) == 1
    page = SOLEAZUR.replace(old, new) if old else SOLEAZUR
    return check(registry.get("soleazur-grcka"), {_PRICES: page})


def test_dobra_strana_nema_problema() -> None:
    report = _soleazur()
    assert (len(report.offers), report.counts.price_cells) == (7, 13)
    assert (report.problems, report.to_look_at, report.log.total()) == ([], [], 0)


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        pytest.param("<td>359€ (449€)</td>", "<td>35O€ (449€)</td>",
                     "ćelija sa ciframa bez cene: 1", id="celija"),
        pytest.param("Termin boravka 22.08.-01.09.", "Termin boravka uskoro",
                     "kolona bez termina: 1", id="kolona"),
        pytest.param("<td>Studio 1/2</td><td>359€", "<td>Studio</td><td>359€",
                     "ćelija sa ciframa bez cene: 2", id="soba"),
        pytest.param(">Neos Marmaras", ">Izmišljeno Selo",
                     "nepoznato mesto 'Izmišljeno Selo', ponuda: 2", id="mesto"),
    ],
)
def test_ono_sto_nije_procitano_je_problem(old: str, new: str, problem: str) -> None:
    assert problem in _soleazur(old, new).problems


def test_adapter_koji_ne_broji_celije(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("travelscrape.core.cells.price_cell", lambda *, read: None)
    assert any("adapter ne broji ćelije" in p for p in _soleazur().problems)


def test_red_koji_adapter_ne_vidi_se_ipak_prijavi() -> None:
    """Tabela van poznatog oblika ne daje ni upozorenje adaptera; brojevi iz nje se vide ovde."""
    table = "<table><tr><td>Vila Druga</td><td>777 €</td></tr></table>"
    (line,) = _soleazur("</body>", f"{table}</body>").to_look_at
    assert "'777 €'" in line


def test_strana_pominje_doplatu_koju_adapter_ne_cita() -> None:
    (line,) = _soleazur("</body>", "<p>Boravišna taksa 2€ dnevno</p></body>").to_look_at
    assert "Boravišna taksa 2€ dnevno" in line


def test_strana_koje_nema_i_strana_viska() -> None:
    other = _PENNY.replace("/1", "/2")
    sitemap = f"<loc>{_PENNY}</loc><loc>{other}</loc>"
    extra = "https://www.oktopod.rs/sr/kontakt"
    report = check(
        registry.get("oktopod-grcka"), {_SITEMAP: sitemap, _PENNY: OKTOPOD, extra: ""}
    )
    assert (report.read, report.missing) == ([_SITEMAP, _PENNY], [other])
    assert report.problems == [f"zadata strana koju adapter nije tražio: {extra}"]


def test_strana_van_domena_agencije_se_ne_cita() -> None:
    with pytest.raises(LookupError, match="allowed_domains"):
        check(
            registry.get("oktopod-grcka"),
            {_SITEMAP: "<loc>https://zlo.example/sr/putovanje/vila/1</loc>"},
        )


def test_bez_spiska_mesta_pise_da_nije_provereno(tmp_path: Path) -> None:
    report = check(registry.get("soleazur-grcka"), {_PRICES: SOLEAZUR}, tmp_path / "nema.yaml")
    assert (report.places_checked, report.problems) == (False, [])


@pytest.mark.parametrize(
    ("arguments", "code", "text"),
    [
        (["soleazur-grcka", f"{_PRICES}={_SOLEAZUR_FILE}"], 0, "Problemi: nema"),
        (["oktopod-grcka", f"{_PRICES}={_SOLEAZUR_FILE}"], 1, "stranu koja nije zadata"),
        (["nema-izvora", f"{_PRICES}={_SOLEAZUR_FILE}"], 1, "nije registrovan"),
        (["soleazur-grcka", str(_SOLEAZUR_FILE)], 1, "ADRESA=FAJL"),
    ],
    ids=["dobro", "nema-strane", "nema-izvora", "bez-adrese"],
)
def test_komanda(arguments: list[str], code: int, text: str) -> None:
    result = CliRunner().invoke(app, ["check", *arguments])
    assert result.exit_code == code, result.output
    assert text in " ".join(result.output.split())


def test_strana_koju_adapter_ne_ume_da_procita_je_problem() -> None:
    from travelscrape.adapters.oktopod import OktopodAdapter

    site = "https://www.oktopod.rs"
    page = f"{site}/sr/putovanje/x/1"
    pages = {
        f"{site}/sitemap.xml": f"<loc>{page}</loc>",
        page: '<table class="CSSTableGenerator"><tr><td>1</td></tr></table>',
    }
    problems = check(OktopodAdapter(), pages).problems
    assert any(page in problem and "bez imena" in problem for problem in problems)
