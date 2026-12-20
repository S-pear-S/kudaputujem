"""Po čemu se posetioci razlikuju kad se broje zahtevi i klikovi."""

from __future__ import annotations

import ipaddress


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
