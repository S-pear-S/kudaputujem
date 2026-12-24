-- Najduze trajanje kruga po izvoru (ZADATAK 156). Jako spor sajt je drzao krug satima, bez uzbune, a
-- svi izvori posle njega su cekali. Skreper posle ovog vremena prekida citanje, krug je neuspeo i
-- nijedna ponuda se ne gasi. Za izvor cije strane puta razmak traju duze, skreper sam produzi rok.
ALTER TABLE source
    ADD COLUMN max_run_minutes INT NOT NULL DEFAULT 180,
    ADD CONSTRAINT ck_source_max_run_minutes CHECK (max_run_minutes BETWEEN 1 AND 1440);
