-- Prava korisnika pod kojim radi API (docs/design/bezbednost-v1.md, odeljak 5, stavka 1).
-- Migracije, skripte i pregled nejasnih imena rade pod vlasnikom baze. Nova tabela ili nova vrsta
-- upisa u API-ju trazi GRANT u svojoj migraciji; bez njega padaju testovi, jer API u njima radi
-- pod ovim korisnikom.

-- Ovde nastaje bez prijave i bez lozinke, jer lozinka ne sme u repo. Nalog je zajednicki za sve
-- baze na serveru, pa mozda vec postoji.
DO
$$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'kudaputujem_api') THEN
        CREATE ROLE kudaputujem_api NOLOGIN;
    END IF;
    -- Privremene tabele podrazumevano sme svako.
    EXECUTE format('REVOKE CREATE, TEMPORARY ON DATABASE %I FROM PUBLIC', current_database());
END
$$;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO kudaputujem_api;

GRANT SELECT ON agency, source, destination, data_version TO kudaputujem_api;
GRANT UPDATE ON data_version TO kudaputujem_api;
-- Dozvolu izvora i njegovu adresu menja samo vlasnik.
GRANT UPDATE (last_run_at, last_success_at, health_status, updated_at) ON source TO kudaputujem_api;

GRANT SELECT, INSERT, UPDATE
    ON crawl_run, destination_alias, accommodation, accommodation_alias, accommodation_proposal,
       offer, departure, exchange_rate
    TO kudaputujem_api;
GRANT SELECT, INSERT ON offer_click TO kudaputujem_api;
GRANT SELECT, INSERT, DELETE ON price_option, surcharge, transport_leg TO kudaputujem_api;
GRANT SELECT, INSERT, UPDATE, DELETE ON departure_price_index TO kudaputujem_api;
