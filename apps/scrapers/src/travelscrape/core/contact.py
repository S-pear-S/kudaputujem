"""Brana živog skrepovanja: bez stvarnog kontakta se tuđi sajt ne obilazi.

User-Agent obećava agenciji adresu na koju može da nam piše. Dok ta adresa ne postoji,
predstavljanje je netačno, pa runa ne sme da krene (CLAUDE.md, tvrdo pravilo o pristojnosti).
"""

from __future__ import annotations

import re

PROJECT_DOMAIN = "kudaputujem.rs"

#: Menja se u True tek kad vlasnik potvrdi da je domen kupljen i da mejl na njemu radi.
PROJECT_DOMAIN_CONFIRMED = False

# Namerno uže od RFC 5322: adresa ide u HTTP zaglavlje, pa razmaci, zagrade, `;` i novi red
# ne smeju da prođu.
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}")
_RESERVED = re.compile(r"(?:^|\.)(?:example\.(?:com|net|org)|example|test|invalid|localhost)$")


class LiveScrapingBlockedError(RuntimeError):
    """Nema stvarnog kontakta, pa runa ne sme da pošalje nijedan zahtev."""


def require_contact(contact_email: str | None) -> str:
    """Vraća proverenu adresu ili diže `LiveScrapingBlockedError` sa razlogom."""
    contact = (contact_email or "").strip().lower()
    if not contact:
        raise _blocked("SCRAPER_CONTACT_EMAIL nije podešen")
    if not _EMAIL.fullmatch(contact):
        raise _blocked(f"SCRAPER_CONTACT_EMAIL nije ispravna adresa: {contact!r}")

    domain = contact.rpartition("@")[2]
    if _RESERVED.search(domain):
        raise _blocked(f"SCRAPER_CONTACT_EMAIL je primer, a ne stvarna adresa: {contact}")
    if not PROJECT_DOMAIN_CONFIRMED and f".{domain}".endswith(f".{PROJECT_DOMAIN}"):
        raise _blocked(f"domen {PROJECT_DOMAIN} nije potvrđen, pa adresa {contact} ne postoji")
    return contact


def _blocked(reason: str) -> LiveScrapingBlockedError:
    return LiveScrapingBlockedError(
        f"Živo skrepovanje je zaustavljeno: {reason}. Agencija mora imati stvarnu adresu iz "
        "User-Agent zaglavlja na koju može da nam piše. Nijedan zahtev nije poslat."
    )
