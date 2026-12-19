-- =====================================================================================
-- Kuda putujem — V13: kapacitet sobe ima jedno značenje, uz najmanji broj plativih osoba
--
-- capacity_adults = osnovni ležajevi, capacity_extra = pomoćni, capacity_total = njihov zbir.
-- min_paying = koliko osoba se najmanje naplaćuje kad soba nije puna; NULL znači da agencija
-- to ne navodi. Vidi docs/design/kapacitet-v1.md.
--
-- Ako neki postojeći red krši pravilo, migracija pada i ništa se ne menja.
-- =====================================================================================

ALTER TABLE price_option
    ADD COLUMN min_paying INT,
    ADD CONSTRAINT price_option_capacity_check CHECK (
        capacity_adults >= 1 AND capacity_extra >= 0
        AND capacity_total = capacity_adults + capacity_extra
    ),
    ADD CONSTRAINT price_option_min_paying_check CHECK (min_paying >= 1);
