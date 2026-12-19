-- =====================================================================================
-- Kuda putujem — V16: potvrda mesta i smeštaja odmah ispravlja već upisane ponude
--
-- offer.destination_raw: mesto kako piše agencija. Bez njega se ne zna koje ponude čekaju
-- koje mesto. Za ponude upisane ranije popunjava se pri sledećem krugu, i kad se nisu menjale.
--
-- accommodation_alias.decided_at: kad je vlasnik potvrdio da ime označava taj smeštaj. Takvo
-- ime važi i kad se vrsta ili zvezdice protive.
--
-- "Vila Marija" i "Hotel Marija" istog izvora posle potvrde mogu da označavaju isti smeštaj, a
-- oba se skraćuju na "marija". Zato u ključ ulazi i puno ime.
-- =====================================================================================

ALTER TABLE offer ADD COLUMN destination_raw TEXT;
CREATE INDEX idx_offer_waiting_destination ON offer (source_id, norm_text(destination_raw))
    WHERE destination_id IS NULL;

ALTER TABLE accommodation_alias ADD COLUMN decided_at TIMESTAMPTZ;

DROP INDEX uq_accommodation_alias;
CREATE UNIQUE INDEX uq_accommodation_alias
    ON accommodation_alias (normalized, COALESCE(source_id, 0), COALESCE(destination_id, 0),
                            COALESCE(accommodation_id, 0), norm_text(raw_name));
