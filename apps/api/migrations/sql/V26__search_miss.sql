-- Broj pretraga bez rezultata po danu i odredistu (I3 u docs/design/funkcije-v1.md).
-- Bez oznake posetioca: nema adrese, vremena ni parametara osim odredista, samo zbir za dan.
CREATE TABLE search_miss (
    day            DATE NOT NULL,
    destination_id INT  NOT NULL REFERENCES destination (id) ON DELETE CASCADE,
    searches       INT  NOT NULL DEFAULT 1 CHECK (searches > 0),
    PRIMARY KEY (day, destination_id)
);
GRANT SELECT, INSERT, UPDATE ON search_miss TO kudaputujem_api;
