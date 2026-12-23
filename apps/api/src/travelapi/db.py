"""psycopg 3 connection pool.

Raw SQL, bez ORM-a (§3 tabela). `numeric` iz Postgresa stiže
kao `Decimal` (psycopg 3 default mapiranje), nikad `float` — pravilo 3.

## `pool.connection()` je već tačno jedna transakcija

`psycopg_pool.ConnectionPool.connection()` uvija `with conn:` (`Connection.__exit__`),
što COMMIT-uje pri čistom izlasku i ROLLBACK-uje pri izuzetku — vidi `psycopg_pool/pool.py`,
provereno čitanjem izvora pre nego što se na to osloni bilo koji pozivalac. Zato je
`transaction()` ovde samo čitljivo ime za `pool.connection()`, ne nova transakciona
semantika: **jedan `with transaction() as conn:` blok = jedna transakcija.** Kad
`OfferWriter` (korak 4, sledeći deo) upisuje ponude jednu po jednu unutar sopstvenog
`with transaction():` bloka po ponudi, loša ponuda rollback-uje SAMO svoju transakciju —
prethodno komitovane ponude u istom batch-u ostaju upisane.

## Zašto lenji singleton, ne otvaranje pri importu

Pool se pravi tek na prvi `get_pool()` poziv, ne na `import travelapi.db`. Da se otvara
pri importu, svaki test/skripta koji uvozi bilo šta iz `travelapi` bi zahtevao živu bazu
i pravio konekciju i kad testira nešto što bazu uopšte ne dodiruje (npr. `test_occupancy.py`).
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, cast

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import settings

log = logging.getLogger(__name__)

# Runtime red je dict[str, Any] (row_factory=dict_row, ispod). ConnectionPool ne prati
# tip reda kroz sopstveni generic parametar bez connection_class=Connection[Row], što bi
# tražilo da se subskriptovan generic prosledi kao pozivljiva klasa psycopg_pool-u — rizičnije
# za runtime nego cast na granici u transaction(). Zato je pool ovde tipiziran sa Any, a
# transaction() vraća tačan tip preko cast-a (informiše mypy o poznatoj činjenici, ne
# zaobilazi proveru tipa strane biblioteke — pravilo 18 govori o Optional koji NE možemo
# opovrgnuti; ovde je red POUZDANO dict jer smo ga sami tako konfigurisali).
Row = dict[str, Any]

_pool: ConnectionPool[psycopg.Connection[Any]] | None = None
#: Veze pod korisnikom upisa (bezbednost-v2 B1). Koriste ih samo rute `/internal` (`ingest_role`).
_ingest_pool: ConnectionPool[psycopg.Connection[Any]] | None = None
_use_ingest: ContextVar[bool] = ContextVar("use_ingest", default=False)


def _open(conninfo: str) -> ConnectionPool[psycopg.Connection[Any]]:
    return ConnectionPool(
        conninfo=conninfo,
        min_size=1,
        max_size=10,
        kwargs={"row_factory": dict_row},
        open=True,
    )


def get_pool() -> ConnectionPool[psycopg.Connection[Any]]:
    """Veze javnog dela, a unutar `ingest_role` veze korisnika upisa."""
    global _pool, _ingest_pool
    if _use_ingest.get():
        if _ingest_pool is None:
            _ingest_pool = _open(_ingest_conninfo())
        return _ingest_pool
    if _pool is None:
        _pool = _open(settings.database_url)
    return _pool


def _ingest_conninfo() -> str:
    """Adresa korisnika upisa. Nikad se tiho ne vraća na javnog korisnika (bezbednost-v2 B1).

    Bez `INGEST_DATABASE_URL` `/internal` radi pod `DATABASE_URL` samo na ovom računaru, gde je to
    vlasnik baze. Na javnom sajtu, ili kad je `DATABASE_URL` javni korisnik, ruta `/internal`
    dobija grešku umesto upisa pod pogrešnim korisnikom.
    """
    if settings.ingest_database_url:
        return settings.ingest_database_url
    if settings.is_public or _user(settings.database_url) == "kudaputujem_api":
        raise RuntimeError(
            "INGEST_DATABASE_URL nije zadat: rute /internal ne rade pod javnim korisnikom"
            " kudaputujem_api ni na javnom sajtu"
        )
    log.warning("INGEST_DATABASE_URL nije zadat: /internal radi pod DATABASE_URL (vlasnik baze)")
    return settings.database_url


@contextmanager
def ingest_role() -> Iterator[None]:
    """Transakcije unutar ovog bloka rade pod korisnikom upisa (`INGEST_DATABASE_URL`).

    Postavlja ga `ApiKeyMiddleware` za rute `/internal`. Vrednost prati zahtev i u nit u kojoj radi
    ruta, a ne prelazi u nove niti (zagrevanje keša posle kruga samo čita, pod javnim korisnikom).
    """
    token = _use_ingest.set(True)
    try:
        yield
    finally:
        _use_ingest.reset(token)


def close_pool() -> None:
    """Zatvara oba pool-a. Poziva se pri gašenju aplikacije (FastAPI lifespan) i posle testova."""
    global _pool, _ingest_pool
    for pool in (_pool, _ingest_pool):
        if pool is not None:
            pool.close()
    _pool = _ingest_pool = None


def require_limited_user() -> None:
    """Javni API ne sme da radi pod vlasnikom baze: rupa u njemu bi tada mogla da obriše tabele.

    Isto važi za korisnika upisa, a javni deo i upis ne smeju da dele korisnika (bezbednost-v2 B1).
    """
    _require_not_owner("DATABASE_URL", "kudaputujem_api")
    if not settings.ingest_database_url or _user(settings.ingest_database_url) == _user(
        settings.database_url
    ):
        raise RuntimeError(
            "INGEST_DATABASE_URL javnog API-ja mora da bude korisnik kudaputujem_ingest,"
            " drugi od onog u DATABASE_URL"
        )
    with ingest_role():
        _require_not_owner("INGEST_DATABASE_URL", "kudaputujem_ingest")


def _require_not_owner(name: str, role: str) -> None:
    with transaction() as conn:
        row = conn.execute(
            """
            SELECT has_schema_privilege('public', 'CREATE') OR EXISTS (
                SELECT 1 FROM pg_class
                WHERE relnamespace = 'public'::regnamespace AND pg_has_role(relowner, 'MEMBER')
            ) AS can_change_schema
            """
        ).fetchone()
    if row is None or row["can_change_schema"]:
        raise RuntimeError(f"{name} javnog API-ja mora da bude korisnik {role}, ne vlasnik baze")


def _user(conninfo: str) -> str:
    return str(psycopg.conninfo.conninfo_to_dict(conninfo).get("user") or "")


@contextmanager
def transaction() -> Iterator[psycopg.Connection[Row]]:
    """Jedna konekcija iz pool-a = jedna transakcija. Vidi docstring modula."""
    with get_pool().connection() as conn:
        yield cast("psycopg.Connection[Row]", conn)


@contextmanager
def public_transaction(timeout: float | None = None) -> Iterator[psycopg.Connection[Row]]:
    """`transaction()` za javne rute, sa rokom (docs/design/brzina-v1.md, N2).

    Bez njega upit radi i kad posetilac odustane, pa nekoliko teških pretraga zauzme sve veze.
    Istek roka diže `QueryCanceled` ili `PoolTimeout`, a `errors.py` ih pretvara u 503. Rok važi
    samo u ovoj transakciji (`SET LOCAL`), pa se veza vraća u pool bez njega. Duži `timeout` je za
    posao u pozadini.
    """
    seconds = settings.public_query_timeout_seconds if timeout is None else timeout
    with get_pool().connection(timeout=seconds) as conn:
        # Ceo broj, jer SET ne prima vezane parametre. Nula bi isključila rok.
        conn.execute(f"SET LOCAL statement_timeout = {max(1, int(seconds * 1000))}")
        yield cast("psycopg.Connection[Row]", conn)
