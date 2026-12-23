"""Devet trajno iskljucenih izvora (odluka 16.08.2026, docs/SOURCES.md, apps/scrapers/CLAUDE.md).

Njihov `robots.txt` blokira skrepere, pa se ne dohvataju nikako: ni stranica, ni `robots.txt`, ni
preusmeravanje, ni recon, ni poddomen. Fetcher odbija takav host pre DNS-a i pre mreze. Spisak u
kodu mora da bude isti kao u dokumentaciji (test_blocked_domains.py).

Preprodavci tih organizatora su takodje van opsega, ali njihovi domeni ovde nisu: spisak domena
preprodavaca u dokumentaciji ne postoji.
"""

from __future__ import annotations

BLOCKED_DOMAINS = frozenset(
    {
        "bigblue.rs",
        "fibula.rs",
        "filiptravel.rs",
        "odeontravel.rs",
        "deustravel.rs",
        "feniks-tours.rs",
        "vivatravel.rs",
        "balkanviator.com",
        "lasta.rs",
    }
)


def blocked_domain(host: str) -> str | None:
    """Blokiran domen kom host pripada, sam ili kao poddomen; inace `None`.

    Ime se poredi bez obzira na velika slova i tacku na kraju (`BigBlue.RS.` je `bigblue.rs`), a
    port se skida. Slicno ime koje nije poddomen (`nebigblue.rs`, `bigblue.rs.primer.com`) prolazi.
    """
    name = host.strip().lower()
    if name.startswith("[") or name.count(":") > 1:
        return None  # IPv6 adresa nije ime domena
    name = name.partition(":")[0].rstrip(".")
    for domain in BLOCKED_DOMAINS:
        if name == domain or name.endswith("." + domain):
            return domain
    return None
