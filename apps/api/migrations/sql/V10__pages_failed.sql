-- =====================================================================================
-- Kuda putujem — V10: broj palih stranica po krugu
--
-- Stranica koja je vratila grešku ne obara krug, ali se njene ponude ne gase. Adrese tih
-- stranica stoje u crawl_run.stats.
-- =====================================================================================

ALTER TABLE crawl_run ADD COLUMN pages_failed INT NOT NULL DEFAULT 0;
