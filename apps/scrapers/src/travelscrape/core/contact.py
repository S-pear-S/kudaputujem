"""Brana živog skrepovanja: bez stvarnog kontakta i potvrđenog domena nema zahteva ka sajtu.

User-Agent obećava agenciji adresu na koju može da nam piše i stranicu o botu na našem
domenu. Dok oboje ne postoji, predstavljanje je netačno (CLAUDE.md, pravilo 3).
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
    """Nema stvarnog kontakta ili potvrđenog domena, pa se ne šalje nijedan zahtev."""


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
    if not PROJECT_DOMAIN_CONFIRMED:
        raise _blocked(f"domen {PROJECT_DOMAIN} nije potvrđen (PROJECT_DOMAIN_CONFIRMED)")
    return contact


def _blocked(reason: str) -> LiveScrapingBlockedError:
    return LiveScrapingBlockedError(
        f"Živo skrepovanje je zaustavljeno: {reason}. User-Agent mora da nosi stvarnu adresu "
        "na koju agencija može da nam piše i naš domen. Nijedan zahtev nije poslat."
    )
