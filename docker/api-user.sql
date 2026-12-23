-- Korisnik baze pod kojim lokalno radi API. Prava mu daje migracija V21.
-- Izvrsava se samo kad je baza prazna; lozinka je razvojna, a baze slusaju samo na ovom racunaru.
CREATE ROLE kudaputujem_api LOGIN PASSWORD 'kudaputujem_api';
-- Korisnik za rute /internal (upis ponuda, krugova i stanja izvora; kurs ne upisuje). Prava mu daju
-- migracije V29 i V30.
CREATE ROLE kudaputujem_ingest LOGIN PASSWORD 'kudaputujem_ingest';
