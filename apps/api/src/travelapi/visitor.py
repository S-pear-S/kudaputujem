"""Po čemu se posetioci razlikuju kad se broje zahtevi, klikovi i pretrage bez rezultata."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Mapping

# CUBOT je marka telefona.
_ROBOT = re.compile(r"(?<!cu)bot|crawl|spider|slurp|preview", re.IGNORECASE)


def is_visit(headers: Mapping[str, str]) -> bool:
    """Robot koji se predstavlja i učitavanje unapred nisu poseta, pa se ne broje. Isto pravilo
    važi za klik i za pretragu bez rezultata. Zaglavlja se samo čitaju, ne upisuju se nigde."""
    agent = headers.get("user-agent", "")
    purpose = headers.get("sec-purpose", "") + headers.get("purpose", "")
    return bool(agent) and not _ROBOT.search(agent) and "prefetch" not in purpose


def visitor_key(host: str) -> str:
    """IPv4 adresa cela, a od IPv6 samo mreža /64.

    Jedan priključak dobija ceo /64, pa bi sa novom adresom po zahtevu svako ograničenje nestalo.
    """
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if isinstance(address, ipaddress.IPv4Address):
        return str(address)
    if address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return str(ipaddress.ip_network((address.packed[:8] + bytes(8), 64)).network_address)
