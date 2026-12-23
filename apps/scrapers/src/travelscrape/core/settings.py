"""Konfiguracija skrepera iz environment varijabli i .env fajla."""

import httpx
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: Jedine adrese na kojima ključ sme da ide preko `http://`: ovaj računar (bezbednost-v2 C4).
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="SCRAPER_",
        extra="ignore",
        # Greška u podešavanjima ne ispisuje unete vrednosti, pa ni ključeve.
        hide_input_in_errors=True,
    )

    # API konekcija
    api_url: str = "http://localhost:8080"
    ingest_api_key: str = "dev-ingest-key"
    # ADMIN kljuc API-ja (SCRAPER_ADMIN_API_KEY). Treba samo za `run --force`: zatvaranje kruga
    # uz `force` gasi sve sto krug nije video, pa ga kljuc skrepera sam ne sme (bezbednost-v2 B2).
    admin_api_key: str | None = None
    # Razmak pre ponovnog slanja serije: ovoliko, pa duplo, pa jos duplo.
    api_retry_wait_s: float = 2.0

    @field_validator("api_url")
    @classmethod
    def _key_goes_encrypted(cls, value: str) -> str:
        """Uz svaki zahtev ide ključ skrepera, pa adresa mora biti https, osim na ovom računaru.
        Adresa se čita istim parserom kojim je koristi klijent (httpx)."""
        try:
            url = httpx.URL(value)
        except httpx.InvalidURL:
            raise ValueError("adresa API-ja nije ispravna") from None
        if url.userinfo:
            raise ValueError("adresa API-ja ne sme da nosi korisnika ni lozinku")
        if url.scheme == "https" and url.host:
            return value
        if url.scheme == "http" and url.host in _LOCAL_HOSTS:
            return value
        raise ValueError(
            f"adresa API-ja mora biti https (http samo za localhost, 127.0.0.1 i ::1), "
            f"a ne {url.scheme or 'bez seme'}://{url.host}"
        )

    # Kontakt koji sajt vidi u User-Agent-u (SCRAPER_CONTACT_EMAIL). Namerno bez
    # podrazumevane vrednosti: bez stvarne adrese se ne šalje nijedan zahtev ka sajtu.
    contact_email: str | None = None

    # Ponašanje skrepera (poštovanje sajtova)
    min_request_delay_s: float = 2.0
    max_concurrent_per_domain: int = 2
    request_timeout_s: float = 30.0
    max_retries: int = 3
    # Najveci raspakovan odgovor. Vece stranice se preskacu i broje kao pale.
    max_response_bytes: int = 10 * 1024 * 1024
    # Toliko palih stranica zaredom znači da je sajt pao, pa se dalje ne obilazi.
    max_consecutive_failed_pages: int = 10

    # Kraj dnevnog kruga: koliko najduze i koliko cesto se pita da li je kes zagrejan.
    cache_warm_timeout_s: float = 1800
    cache_warm_poll_s: float = 10

    # Pipeline
    batch_size: int = 50
    dry_run: bool = False


settings = Settings()
