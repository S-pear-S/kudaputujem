-- Poseban korisnik baze za /internal (bezbednost-v2 B1, ZADATAK 116). Upis ponuda, krugova, kursa
-- i stanja izvora radi samo on; javni deo API-ja (kudaputujem_api) ostaje bez prava upisa u te
-- tabele, pa rupa u javnom delu (npr. SQL injekcija) ne moze da menja ponude ni cene.
-- Isti proces API-ja drzi dve veze: rute /internal rade pod ovim korisnikom (INGEST_DATABASE_URL),
-- sve ostalo pod kudaputujem_api (DATABASE_URL). Lozinka se zadaje van repoa, kao za V21.
DO
$$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'kudaputujem_ingest') THEN
        CREATE ROLE kudaputujem_ingest NOLOGIN;
    END IF;
END
$$;
GRANT USAGE ON SCHEMA public TO kudaputujem_ingest;

-- Sve sto je /internal do sada imao preko kudaputujem_api (V21, V23 do V26), osim upisa kursa:
-- exchange_rate pise samo pricing/nbs.py, koji pokrece vlasnik baze.
GRANT SELECT ON agency, source, destination, data_version, offer_click, search_miss, exchange_rate
    TO kudaputujem_ingest;
GRANT UPDATE ON data_version TO kudaputujem_ingest;
GRANT UPDATE (last_run_at, last_success_at, health_status, updated_at, alert_state, paused_until,
              pause_reason, blocked_times)
    ON source TO kudaputujem_ingest;
GRANT SELECT, INSERT, UPDATE
    ON crawl_run, destination_alias, accommodation, accommodation_alias, accommodation_proposal,
       offer, departure
    TO kudaputujem_ingest;
GRANT SELECT, INSERT, DELETE ON price_option, surcharge, transport_leg TO kudaputujem_ingest;
GRANT SELECT, INSERT, UPDATE, DELETE ON departure_price_index TO kudaputujem_ingest;
GRANT SELECT, INSERT, UPDATE (valid_to) ON price_history TO kudaputujem_ingest;

-- Javnom delu ostaje citanje, i upis samo onoga sto posetilac stvara: klik i pretraga bez rezultata.
-- REVOKE nad tabelom oduzima i prava nad pojedinim kolonama (source, price_history).
REVOKE UPDATE ON data_version, source FROM kudaputujem_api;
REVOKE INSERT, UPDATE
    ON crawl_run, destination_alias, accommodation, accommodation_alias, accommodation_proposal,
       offer, departure, exchange_rate
    FROM kudaputujem_api;
REVOKE INSERT, DELETE ON price_option, surcharge, transport_leg FROM kudaputujem_api;
REVOKE INSERT, UPDATE, DELETE ON departure_price_index FROM kudaputujem_api;
REVOKE INSERT, UPDATE ON price_history FROM kudaputujem_api;
