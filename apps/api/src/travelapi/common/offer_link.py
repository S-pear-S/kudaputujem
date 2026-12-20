"""Link ponude sme da vodi samo na domen agencije: adresa dolazi iz tuđeg HTML-a."""

from __future__ import annotations

import re
from collections.abc import Iterable

# Strogo, jer pregledač adresu čita drugačije od `urlsplit`: `https://zlo.rs\@agencija.rs` ga vodi
# na zlo.rs. Posle domena sme samo putanja, upit ili ništa, pa nema ni naloga ni porta. Dalje je
# zabranjen samo kontrolni znak: razmak i naša slova agencije često ostave u putanji.
_LINK = re.compile(r"https?://([a-z0-9.-]+)(?:[/?#][^\x00-\x1f\x7f]*)?", re.IGNORECASE)


def _domain(url: str) -> str | None:
    match = _LINK.fullmatch(url)
    return match.group(1).lower().removeprefix("www.") if match else None


def leads_to_agency(url: str, base_url: str, link_domains: Iterable[str]) -> bool:
    """`base_url` i `link_domains` su iz tabele `source`, i upisuje ih samo vlasnik."""
    domain = _domain(url)
    return domain is not None and domain in {_domain(base_url), *link_domains}
