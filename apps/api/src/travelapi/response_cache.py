"""Keš gotovih odgovora javnih ruta, u memoriji procesa (docs/design/brzina-v1.md, odeljak 7).

Ponude se menjaju jednom dnevno, pa isti upit između dva kruga ima isti odgovor. Sve se odbacuje kad
se promeni verzija podataka u bazi: na kraju uspešnog kruga i posle primene novog kursa. Verzija je
u bazi, a ne u memoriji, jer kurs primenjuje poseban program, a API može da radi u više procesa.

Uz verziju se čita i spisak uključenih izvora: agencija koja traži uklanjanje nestaje odmah.

Ono što se menja bez nove verzije (broj klikova, svežina) kasni najviše koliko i rok. Rok zajedno sa
rokom na CDN-u iznosi sat i po, koliko je vlasnik dozvolio (ADR 0006, tačka 19).
"""

from __future__ import annotations

import logging
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import Lock
from typing import NoReturn

import psycopg
from fastapi import Response
from pydantic import BaseModel

from . import db
from .config import settings
from .errors import ApiError, QueryTimeoutError

log = logging.getLogger(__name__)

_Version = tuple[int, tuple[int, ...]]

#: Ono sto unos zauzima pored tela: kljuc, zapis i mesto u recniku. Bez ovoga bi mnogo malih unosa
#: (zapamcene greske) proslo ispod granice velicine.
_ENTRY_OVERHEAD = 512


def data_changed(conn: psycopg.Connection[db.Row]) -> None:
    """Poziva se u transakciji koja je promenila podatke, pa verzija važi tek sa njima."""
    conn.execute("UPDATE data_version SET version = version + 1")


def _read_version() -> _Version | None:
    with db.public_transaction() as conn:
        row = conn.execute(
            """
            SELECT version, ARRAY(
                SELECT s.id FROM source s JOIN agency a ON a.id = s.agency_id
                WHERE s.is_enabled AND a.is_active ORDER BY s.id
            ) AS sources
            FROM data_version
            """
        ).fetchone()
    return None if row is None else (row["version"], tuple(row["sources"]))


@dataclass(frozen=True)
class _Remembered:
    """Zapamcena greska bez samog izuzetka (ZADATAK 117).

    Izuzetak nosi trag, a trag drzi okvire funkcija i njihove lokalne promenljive: u pretrazi sve
    procitane cene. Zato se pamti samo ono od cega se pravi odgovor, a svaki pogodak dobija nov
    izuzetak, pa niti ne dele isti objekat.
    """

    kind: type[ApiError]
    message: str
    code: str
    status_code: int

    @classmethod
    def of(cls, error: ApiError) -> _Remembered:
        return cls(type(error), error.message, error.code, error.status_code)

    def raise_new(self) -> NoReturn:
        # Bez `__init__` podklase, jer one primaju razlicite argumente; poruka je vec gotova.
        error = self.kind.__new__(self.kind)
        ApiError.__init__(error, self.message)
        error.code = self.code
        error.status_code = self.status_code
        raise error


@dataclass
class _Making:
    """Odgovor koji se upravo računa."""

    lock: Lock = field(default_factory=Lock)
    interested: int = 0


class ResponseCache:
    def __init__(self) -> None:
        self._lock = Lock()  # rute rade u više niti
        self._version: _Version | None = None
        self._checked_at = float("-inf")
        #: Od najdavnije traženog: (kad je nastao, telo odgovora ili zapamćena greška).
        self._entries: OrderedDict[Hashable, tuple[float, bytes | _Remembered]] = OrderedDict()
        self._size = 0
        self._making: dict[Hashable, _Making] = {}

    def get_or_make(
        self,
        key: Hashable,
        make: Callable[[], BaseModel],
        *,
        keep: Callable[[BaseModel], bool] | None = None,
        remember: tuple[type[ApiError], ...] = (),
    ) -> Response:
        """Odgovor iz keša, ili nov. `key` mora da sadrži sve od čega odgovor zavisi.

        Odgovor za koji `keep` kaže `False` ne čuva se nigde: ni ovde ni na CDN-u ni u pregledaču
        (nepotpuna procena, bezbednost-v2 A3). Sledeći isti zahtev ga računa ponovo.

        Greška iz `remember` se pamti kraće (`response_cache_error_seconds`) i isti zahtev je do
        tada dobija bez računanja (preširoka pretraga, bezbednost-v2 A2). Ostale greške se ne pamte.
        """
        if settings.response_cache_seconds <= 0:
            result = make()
            return _response(_render(result), stored=keep is None or keep(result))
        version = self.current_version()
        body = self._get(key)
        if body is None:
            with self._only_one(key, settings.public_query_timeout_seconds):
                body = self._get(key)
                if body is None:
                    try:
                        result = make()
                    except remember as error:
                        self._put(key, _Remembered.of(error), version)
                        raise
                    body = _render(result)
                    if keep is not None and not keep(result):
                        return _response(body, stored=False)
                    self._put(key, body, version)
        if isinstance(body, _Remembered):
            body.raise_new()
        return _response(body)

    def refresh(self, key: Hashable, make: Callable[[], BaseModel], *, timeout: float) -> None:
        """Računa odgovor i kad ga keš već ima. Dok nov ne stigne, posetioci dobijaju stari."""
        version = self.current_version()
        with self._only_one(key, timeout):
            self._put(key, _render(make()), version)

    @contextmanager
    def _only_one(self, key: Hashable, timeout: float) -> Iterator[None]:
        """Isti upit računa samo jedan, a ostali čekaju njegov odgovor. Bez ovoga bi posle brisanja
        keša svi pokrenuli istu tešku pretragu, pa nijedna ne bi stigla pre roka."""
        with self._lock:
            making = self._making.setdefault(key, _Making())
            making.interested += 1
        try:
            if not making.lock.acquire(timeout=timeout):
                raise QueryTimeoutError
            try:
                yield
            finally:
                making.lock.release()
        finally:
            with self._lock:
                making.interested -= 1
                if making.interested == 0:
                    del self._making[key]

    def clear(self) -> None:
        with self._lock:
            self._checked_at = float("-inf")
            self._drop_all()

    def current_version(self, *, fresh: bool = False) -> _Version | None:
        now = time.monotonic()
        with self._lock:
            if not fresh and now - self._checked_at < settings.response_cache_check_seconds:
                return self._version
            self._checked_at = now
        try:
            version = _read_version()
        except psycopg.Error as error:
            # Sačuvani odgovori važe do svog roka i kad baza ne stiže da odgovori.
            log.warning("Verzija podataka nije pročitana: %s", type(error).__name__)
            return self._version
        with self._lock:
            if version != self._version:
                self._drop_all()
                self._version = version
            return version

    def _get(self, key: Hashable) -> bytes | _Remembered | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            created_at, body = entry
            limit = (
                settings.response_cache_error_seconds
                if isinstance(body, _Remembered)
                else settings.response_cache_seconds
            )
            if time.monotonic() - created_at >= limit:
                self._remove(key)
                return None
            self._entries.move_to_end(key)
            return body

    def _put(self, key: Hashable, body: bytes | _Remembered, version: _Version | None) -> None:
        if _size(body) > settings.response_cache_max_bytes:
            return
        with self._lock:
            if version != self._version:
                return  # podaci su se promenili dok je odgovor računat
            self._remove(key)
            self._entries[key] = (time.monotonic(), body)
            self._size += _size(body)
            while self._size > settings.response_cache_max_bytes:
                self._remove(next(iter(self._entries)))

    def _remove(self, key: Hashable) -> None:
        entry = self._entries.pop(key, None)
        if entry is not None:
            self._size -= _size(entry[1])

    def _drop_all(self) -> None:
        self._entries.clear()
        self._size = 0


def _size(body: bytes | _Remembered) -> int:
    return _ENTRY_OVERHEAD + (len(body) if isinstance(body, bytes) else len(body.message))


def _render(result: BaseModel) -> bytes:
    return result.model_dump_json(by_alias=True).encode()


def _response(body: bytes, *, stored: bool = True) -> Response:
    """Samo uspešan odgovor nosi ova zaglavlja; greška se nigde ne čuva."""
    if not stored:
        return Response(
            body,
            media_type="application/json",
            headers={
                "Cache-Control": "no-store",
                "CDN-Cache-Control": "no-store",
                "Access-Control-Allow-Origin": settings.cors_allowed_origins[0],
                "Vary": "Origin",
            },
        )
    return Response(
        body,
        media_type="application/json",
        headers={
            "Cache-Control": f"public, max-age={settings.search_cache_seconds}",
            # Posebno zaglavlje, jer `s-maxage` na Cloudflare-u isključuje `stale-while-revalidate`.
            "CDN-Cache-Control": (
                f"public, max-age={settings.cdn_cache_seconds}, "
                f"stale-while-revalidate={settings.cdn_stale_seconds}"
            ),
            # CORS zaglavlje inače ide samo uz zahtev koji ima Origin. Cloudflare ne gleda `Vary:
            # Origin`, pa bi odgovor sačuvan bez njega svima pokvario predloge mesta.
            "Access-Control-Allow-Origin": settings.cors_allowed_origins[0],
            "Vary": "Origin",
        },
    )


cache = ResponseCache()
