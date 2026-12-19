-- Klik na "Na sajt" (ADR 0006, tacka 17): belezi se samo vreme, ponuda i termin.

-- Oznaka posetioca se ne cuva. Kolona nikad nije punjena.
ALTER TABLE offer_click DROP COLUMN session_hash;

-- Obrisan termin ne brise klik: on i dalje pripada ponudi.
ALTER TABLE offer_click
    ADD COLUMN departure_id BIGINT REFERENCES departure (id) ON DELETE SET NULL;
CREATE INDEX idx_offer_click_departure ON offer_click (departure_id);
