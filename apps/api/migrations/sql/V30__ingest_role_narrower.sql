-- Korisniku upisa (kudaputujem_ingest) oduzima UPDATE koji rute /internal ne koriste (ZADATAK 119,
-- bezbednost-v2 B1). Ove tabele menjaju samo skripte koje pokrece vlasnik baze:
--   destination_alias, accommodation_alias, accommodation_proposal: review (geo i accommodation);
--   departure_price_index: price_index.apply_latest_rates (posle nove kursne liste, nbs.py).
-- /internal u njih samo upisuje nove redove: alias i predlog sa ON CONFLICT DO NOTHING (dovoljan je
-- INSERT), a indeks cena brisanjem i ponovnim upisom redova jedne ponude (rebuild_offer).
-- Nijedna ruta /internal ne radi SELECT ... FOR UPDATE ni ON CONFLICT DO UPDATE nad ovim tabelama.
REVOKE UPDATE
    ON destination_alias, accommodation_alias, accommodation_proposal, departure_price_index
    FROM kudaputujem_ingest;
