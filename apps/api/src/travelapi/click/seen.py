"""Zaštita od napumpavanja: ista adresa se za jednu ponudu broji jednom dnevno. Isti mehanizam
broji pretragu bez rezultata jednom po adresi, mestu i danu (`search/misses.py`).

Adresa se ne čuva ni ovde: u memoriji stoji samo heš sa slučajnom solju, koja se menja svakog
dana i nigde se ne upisuje. Bez soli se iz heša adresa ne može dobiti probanjem svih adresa.

OGRANIČENJA, prihvaćena za sada:

* Skup je u memoriji procesa. Svaki uvicorn worker broji za sebe i restart ga briše.
* Ljudi iza iste adrese (firma, mobilna mreža) broje se kao jedan posetilac. Broj je zato pre
  manji nego veći od stvarnog.
* Skup ima gornju granicu (`seen_max_keys`). Posle nje se do kraja dana nov klik ne broji, a u
  log ide jedno upozorenje (bezbednost-v2 A4). Broj je tada manji od stvarnog, nikad veći.
* Iza proxy-ja važi isto što i za ograničenje zahteva (`rate_limit.py`): bez
  `--forwarded-allow-ips` svi posetioci izgledaju kao jedan.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import date
from threading import Lock

from ..config import settings

log = logging.getLogger(__name__)


class SeenToday:
    def __init__(self) -> None:
        self._lock = Lock()  # rute rade u više niti
        self._day: date | None = None
        self._salt = b""
        self._seen: set[bytes] = set()
        self._full_warned = False

    def is_first(self, client: str, item: int | str, day: date) -> bool:
        """Da li je ovo prvi put da ta adresa tog dana traži `item` (ponudu, mesto). Poziv ga i
        pamti."""
        with self._lock:
            if day != self._day:
                self._day = day
                self._salt = secrets.token_bytes(32)
                self._seen.clear()
                self._full_warned = False
            digest = hashlib.blake2b(
                f"{item} {client}".encode(), key=self._salt, digest_size=16
            ).digest()
            if digest in self._seen:
                return False
            if len(self._seen) >= settings.seen_max_keys:
                if not self._full_warned:
                    self._full_warned = True
                    log.warning(
                        "Skup viđenih je pun (%d); novi se do kraja dana ne broje",
                        settings.seen_max_keys,
                    )
                return False
            self._seen.add(digest)
            return True

    def reset(self) -> None:
        with self._lock:
            self._day = None
            self._seen.clear()


seen = SeenToday()
