-- =====================================================================================
-- Kuda putujem — V9: broj nepromenjenih ponuda po krugu
--
-- Ponuda čiji se sadržaj nije promenio jeste viđena. Bez ovog broja je krug u kome je
-- sve isto izgledao kao prazan, dobijao SUSPECT, i nestale ponude se nikad nisu gasile.
-- =====================================================================================

ALTER TABLE crawl_run ADD COLUMN items_unchanged INT NOT NULL DEFAULT 0;
