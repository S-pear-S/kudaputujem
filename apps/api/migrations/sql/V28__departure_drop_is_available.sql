-- Popunjenost termina vodi samo sold_out_at (funkcije-v1, 1.1; zadatak 103). is_available je
-- znacio isto sto i prazan sold_out_at, a pretraga ga vise ne cita.
-- Termin koji bi bio popunjen a nema datum dobija ga pre brisanja, da se popunjen ne pojavi kao slobodan.
UPDATE departure SET sold_out_at = COALESCE(updated_at, now())
WHERE NOT is_available AND sold_out_at IS NULL;

-- Delimicni indeks iz V1 zavisi od kolone i nestaje sa njom; isti indeks ide nad sold_out_at.
DROP INDEX IF EXISTS idx_departure_dates;
ALTER TABLE departure DROP COLUMN is_available;
CREATE INDEX idx_departure_dates ON departure (start_date, end_date) WHERE sold_out_at IS NULL;
