"""Zaštita od napumpavanja: ista adresa se za jednu ponudu broji jednom dnevno.

Adresa se ne čuva ni ovde: u memoriji stoji samo heš sa slučajnom solju, koja se menja svakog
dana i nigde se ne upisuje. Bez soli se iz heša adresa ne može dobiti probanjem svih adresa.

OGRANIČENJA, prihvaćena za sada:

* Skup je u memoriji procesa. Svaki uvicorn worker broji za sebe i restart ga briše.
* Ljudi iza iste adrese (firma, mobilna mreža) broje se kao jedan posetilac. Broj je zato pre
  manji nego veći od stvarnog.
* Iza proxy-ja važi isto što i za ograničenje zahteva (`rate_limit.py`): bez
  `--forwarded-allow-ips` svi posetioci izgledaju kao jedan.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import date
from threading import Lock


class SeenToday:
    def __init__(self) -> None:
        self._lock = Lock()  # rute rade u više niti
        self._day: date | None = None
        self._salt = b""
        self._seen: set[bytes] = set()

    def is_first(self, client: str, offer_id: int, day: date) -> bool:
        """Da li je ovo prvi klik te adrese na tu ponudu tog dana. Poziv ga i pamti."""
        with self._lock:
            if day != self._day:
                self._day = day
                self._salt = secrets.token_bytes(32)
                self._seen.clear()
            digest = hashlib.blake2b(
                f"{offer_id} {client}".encode(), key=self._salt, digest_size=16
            ).digest()
            if digest in self._seen:
                return False
            self._seen.add(digest)
            return True

    def reset(self) -> None:
        with self._lock:
            self._day = None
            self._seen.clear()


seen = SeenToday()
