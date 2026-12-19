-- =====================================================================================
-- Kuda putujem — V11: isto skraćeno ime sme da označava dva smeštaja u istom mestu
--
-- "Vila Marija" i "Hotel Marija" se oba skraćuju na "marija". Dosadašnji indeks je dozvoljavao
-- samo jedan takav red po izvoru i mestu, pa se drugi objekat nije pamtio i svaka njegova
-- promena bi napravila nov smeštaj. Zato u ključ ulazi i accommodation_id.
-- =====================================================================================

DROP INDEX uq_accommodation_alias;

CREATE UNIQUE INDEX uq_accommodation_alias
    ON accommodation_alias (normalized, COALESCE(source_id, 0), COALESCE(destination_id, 0),
                            COALESCE(accommodation_id, 0));
