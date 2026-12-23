"""Ime programa i putanja iz User-Agent-a su isti kao na webu (ZADATAK 129).

Agencija koja u logu vidi `KudaPutujemBot/0.1 (+https://.../bot; ...)` otvara tu adresu i mora
da stigne na deo stranice "O sajtu" za agencije, gde piše isto ime. Web ih drži u
`apps/web/lib/about.ts`, a preusmerenje sa te putanje proverava `apps/web/tests/o-sajtu.test.tsx`.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from travelscrape.core.fetch import USER_AGENT, build_user_agent

_ABOUT = Path(__file__).resolve().parents[2] / "web" / "lib" / "about.ts"


def _web_constant(name: str) -> str:
    found = re.findall(rf"export const {name} = '([^']*)';", _ABOUT.read_text(encoding="utf-8"))
    assert len(found) == 1, f"{name} nije jednom u {_ABOUT}"
    return found[0]


def _parts(user_agent: str) -> tuple[str, str]:
    """Ime programa i putanja adrese iz zagrade."""
    match = re.fullmatch(r"([A-Za-z]+)/[\d.]+ \(\+(\S+); .+\)", user_agent)
    assert match, user_agent
    return match[1], urlsplit(match[2]).path


def test_ime_programa_i_putanja_su_isti_kao_na_webu() -> None:
    expected = (_web_constant("BOT_NAME"), _web_constant("BOT_PATH"))
    assert _parts(build_user_agent("kontakt@primer.rs")) == expected
    assert _parts(USER_AGENT) == expected
