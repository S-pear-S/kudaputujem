-- Svaka pretraga pita da li ijedna ponuda ima obaveznu doplatu. Bez indeksa bi, dok takvih nema,
-- citala celu tabelu.
CREATE INDEX idx_surcharge_mandatory ON surcharge (offer_id) WHERE kind = 'MANDATORY';
