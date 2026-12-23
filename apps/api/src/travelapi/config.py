"""Sva podešavanja na jednom mestu — ADR 0001 korak 4.

Kad konfiguracija fali, server treba da padne odmah pri pokretanju sa jasnom porukom, ne na
prvom zahtevu. `DATABASE_URL` je isti izvor koji već koriste
`alembic` (migrations/env.py) i `travelscrape`/`test_sql_parity.py` — jedna kopija
konekcionog stringa.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from psycopg.conninfo import conninfo_to_dict
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Apsolutna putanja do .env u korenu repoa — ne zavisi od radnog direktorijuma iz kog
# se uvicorn/pytest pokreće (za razliku od relativnog ".env", koje bi tražilo
# apps/api/.env kad se pokrene iz apps/api). Ako je DATABASE_URL već u okruženju
# (isti obrazac kao migrations/env.py i test_sql_parity.py), taj ima prednost —
# pydantic-settings čita process env pre .env fajla.
_REPO_ROOT_ENV = Path(__file__).resolve().parents[4] / ".env"


#: Ključ kraći od ovoga ne štiti `/internal/*`. Pravi se sa `openssl rand -hex 32`.
MIN_KEY_LENGTH = 32
_DEVELOPMENT_KEYS = ("dev-ingest-key", "dev-admin-key")
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


def is_local_database(database_url: str, *, port: str, dbname: str) -> bool:
    """Da li adresa vodi na tu bazu na ovom računaru, i samo na nju.

    Port mora da piše: bez njega libpq ide na 5432, gde je razvojna baza.
    """
    info = conninfo_to_dict(database_url)
    return (
        info.get("host") in ("localhost", "127.0.0.1")
        and info.get("port") == port
        and info.get("dbname") == dbname
        and "hostaddr" not in info
    )


def is_preview_database(database_url: str) -> bool:
    """`postgres-preview` iz docker-compose.yml."""
    return is_local_database(database_url, port="5435", dbname="kudaputujem_preview")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_REPO_ROOT_ENV),
        env_file_encoding="utf-8",
        extra="ignore",
        # Greška pri pokretanju ide u log, a ulaz sadrži lozinku baze i ključeve.
        hide_input_in_errors=True,
    )

    # Isti podrazumevani obrazac kao .env.example / docker-compose.yml: polja imaju razvojne
    # vrednosti i nisu obavezna. Test kolekcija ne sme da pukne samo zato
    # što neki nepovezan test (npr. test_occupancy.py) uvozi nešto iz travelapi paketa.
    database_url: str = "postgresql://kudaputujem:promeni_me@localhost:5432/kudaputujem"
    # Korisnik baze za rute /internal (bezbednost-v2 B1): samo on sme da upisuje ponude, krugove
    # i stanje izvora (kurs upisuje samo vlasnik baze). Prazno znaci isti kao `database_url`, sto
    # vazi samo na ovom racunaru, pod vlasnikom.
    ingest_database_url: str = ""

    # Zaštita /internal/ i /admin/ (§8 pravilo 16: namerno
    # odvojeni ključevi, skreper koji procuri ne sme da briše agencije).
    # Prazan ključ bi pustio zahtev bez zaglavlja.
    ingest_api_key: str = Field(default=_DEVELOPMENT_KEYS[0], min_length=1)
    admin_api_key: str = Field(default=_DEVELOPMENT_KEYS[1], min_length=1)

    # ingest
    suspect_ratio: float = 0.5
    # Najveći udeo palih stranica posle koga krug nije pouzdan.
    suspect_failed_pages_ratio: float = 0.2
    # Provera pre upisa, prema prethodnom dobrom krugu (docs/design/osvezavanje-v1.md, odeljak 4).
    check_no_price_increase: float = 0.1
    check_departures_drop: float = 0.5
    check_price_change: float = 0.5
    history_window: int = 5
    # Stanje izvora (crawl/health.py). Blaže od pragova za SUSPECT: krug je prošao, ali slabije.
    health_failed_pages_ratio: float = 0.1
    health_offers_drop: float = 0.25
    health_max_hours_without_success: int = 48
    # Pauza izvora posle 403, 429 ili `Retry-After` (crawl/pause.py): prva, pa duplo do najveće.
    pause_first_hours: int = 24
    pause_max_hours: int = 7 * 24
    # Kad sajt u `Retry-After` traži duže od naše pauze, poštuje se, ali najviše ovoliko.
    pause_max_retry_after_hours: int = 30 * 24
    # Kanal za uzbune (alerts.py). Mejl se dodaje kad bude domen i adresa za slanje.
    alert_channel: Literal["log"] = "log"
    max_offers_per_batch: int = 500
    # Ponuda preko ovoga se odbija pri upisu, kao druge greške u podacima (ZADATAK 107). Najviše
    # viđeno u sačuvanim stranicama: 10 termina po ponudi i 4 cene po terminu; granica je 10 puta
    # toliko.
    max_departures_per_offer: int = 100
    max_prices_per_departure: int = 40
    # Najveca cena jedne stavke (i puna cena pre popusta), za drugu valutu po kursu. Veca je skoro
    # sigurno pogresno procitan broj (pravilo 5); ponuda ide u neuspele (bezbednost-v2 B4).
    max_price_eur: Decimal = Decimal("50000.00")

    # Sentry ili GlitchTip (error_reporting.py). Prazno: ništa se ne šalje.
    sentry_dsn: str = ""

    # Najveće telo zahteva. Telo šalje samo skreper, u serijama.
    max_request_bytes: int = 20 * 1024 * 1024

    # pretraga
    search_default_page_size: int = 20
    search_max_page_size: int = 100
    search_max_staleness_hours: int = 96
    # Granica računanja za pretragu sa decom ili brojem soba (search-v2.md, 3.2). Preko nje 422.
    search_party_max_candidates: int = 5000
    search_party_max_solver_seconds: float = 2
    # Isto za detalje ponude i poređenje; preko roka termin ostaje bez procene, ne 422
    # (ZADATAK 107).
    offer_party_max_solver_seconds: float = 2

    # Koliko dana se istekao i popunjen termin još prikazuje (docs/decisions/0006, tačka 5).
    expired_shown_days: int = 7
    sold_out_shown_days: int = 30

    # Rok za jedan upit i za čekanje na slobodnu vezu, samo na javnim rutama. Posle njega ide 503.
    public_query_timeout_seconds: float = 5

    # Keš odgovora javnih ruta. Posetilac sme da vidi odgovor star najviše sat i po
    # (docs/decisions/0006, tačka 19), pa zbir prva tri roka ne sme da pređe 5400 s.
    response_cache_seconds: int = 1500  # u memoriji API-ja; 0 isključuje keš
    # Preširoka pretraga (422) se pamti kraće, samo u API-ju (bezbednost-v2 A2).
    response_cache_error_seconds: int = 600
    cdn_cache_seconds: int = 300
    cdn_stale_seconds: int = 3600  # CDN još toliko sme da da star odgovor dok traži nov
    response_cache_max_bytes: int = 32 * 1024 * 1024
    # Koliko često se proverava da li su podaci promenjeni.
    response_cache_check_seconds: float = 5
    # Zagrevanje keša u pozadini (warmup.py). Obnova mora da stigne pre isteka keša.
    warm_up_cache: bool = True
    warm_up_quiet_seconds: float = 30  # koliko podaci miruju posle promene
    warm_up_every_seconds: float = 1200
    warm_up_query_timeout_seconds: float = 60
    # Koliko sekundi browser sme da čuva odgovor.
    search_cache_seconds: int = 60

    # javni /api/*
    cors_allowed_origins: list[str] = ["http://localhost:3000"]
    # Po IP adresi posetioca, i kad zahtev stigne preko web servera (vidi rate_limit.py).
    api_rate_limit_per_minute: int = 120
    # Pretraga, detalji i poređenje sa decom ili sobama, uz opšte ograničenje: solver košta i do
    # sto puta više od obične pretrage (bezbednost-v2 A2).
    api_party_rate_limit_per_minute: int = 30
    # Najviše parova (posetilac, ponuda ili mesto) koje `click/seen.py` pamti u danu, po skupu
    # (bezbednost-v2 A4).
    seen_max_keys: int = 100_000

    # Koliko RSD za jedinicu valute kad u `exchange_rate` nema kursa. Služi SAMO za
    # poređenje cena u različitim valutama i za cenu u valuti koju posetilac izabere.
    # Valuta koje nema ni ovde ne dobija red u indeksu cena.
    fallback_rates_rsd: dict[str, Decimal] = {
        "EUR": Decimal("117.20"),
        "USD": Decimal("108.00"),
        "CHF": Decimal("124.00"),
        "GBP": Decimal("138.00"),
        "BAM": Decimal("59.90"),
    }
    # Dan kad su rezervni kursevi upisani. Napomena o kursu ga navodi (ADR 0006, tačka 31).
    fallback_rates_date: date = date(2026, 12, 19)
    # Uključuje se tek kad vlasnik potvrdi uslove korišćenja sajta NBS (`pricing/nbs.py`).
    nbs_rates_enabled: bool = False

    # Samo za lokalni pregled (docs/PREGLED.md): dan od kog pretraga računa da je danas,
    # jer su termini u fixture-ima prošli. Van baze za pregled API sa ovim ne može da se pokrene.
    preview_today: date | None = None

    @property
    def is_public(self) -> bool:
        """Da li API radi za javni sajt. Bez posebnog prekidača, jer bi njega neko zaboravio:
        javni sajt ne radi bez svoje adrese u `CORS_ALLOWED_ORIGINS`."""
        hosts = [urlsplit(origin).hostname for origin in self.cors_allowed_origins]
        # Bez `host` u adresi libpq ide na ovaj računar.
        hosts.append(str(conninfo_to_dict(self.database_url).get("host") or "localhost"))
        return any(host not in _LOCAL_HOSTS for host in hosts)

    def require_strong_keys(self) -> None:
        """Zove je samo API pri pokretanju: komandni alati rade nad bazom i ključ im ne treba."""
        if not self.is_public:
            return
        keys = {"INGEST_API_KEY": self.ingest_api_key, "ADMIN_API_KEY": self.admin_api_key}
        for name, key in keys.items():
            if key in _DEVELOPMENT_KEYS or len(key) < MIN_KEY_LENGTH:
                raise ValueError(
                    f"{name} na javnom sajtu mora da ima bar {MIN_KEY_LENGTH} znaka"
                    " i da nije razvojni"
                )
        if self.ingest_api_key == self.admin_api_key:
            raise ValueError("INGEST_API_KEY i ADMIN_API_KEY moraju da se razlikuju")

    @model_validator(mode="after")
    def _preview_only_on_preview_database(self) -> Self:
        if self.preview_today is not None and not is_preview_database(self.database_url):
            raise ValueError("PREVIEW_TODAY je dozvoljen samo uz postgres-preview na portu 5435")
        return self


settings = Settings()
