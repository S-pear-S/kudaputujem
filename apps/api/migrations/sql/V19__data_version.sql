-- Verzija podataka koje pretraga prikazuje. Raste na kraju uspesnog kruga i posle promene kursa, a
-- svaki proces API-ja po njoj zna kad da odbaci sacuvane odgovore (docs/design/brzina-v1.md, 7).
CREATE TABLE data_version
(
    id      SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    version BIGINT NOT NULL      DEFAULT 1
);
INSERT INTO data_version DEFAULT VALUES;
