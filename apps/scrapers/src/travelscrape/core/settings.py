"""Konfiguracija skrepera iz environment varijabli i .env fajla."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="SCRAPER_",
        extra="ignore",
    )

    # API konekcija
    api_url: str = "http://localhost:8080"
    ingest_api_key: str = "dev-ingest-key"
    # ADMIN kljuc API-ja (SCRAPER_ADMIN_API_KEY). Treba samo za `run --force`: zatvaranje kruga
    # uz `force` gasi sve sto krug nije video, pa ga kljuc skrepera sam ne sme (bezbednost-v2 B2).
    admin_api_key: str | None = None
    # Razmak pre ponovnog slanja serije: ovoliko, pa duplo, pa jos duplo.
    api_retry_wait_s: float = 2.0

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
