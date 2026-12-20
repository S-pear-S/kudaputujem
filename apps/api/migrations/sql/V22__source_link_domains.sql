-- Domeni na koje sme da vodi link ponude, pored domena iz `base_url` (npr. agencija koja
-- rezervacije drzi na drugom domenu). Upisuje ih vlasnik. Tacan domen, bez `www.` i bez poddomena.
ALTER TABLE source
    ADD COLUMN link_domains TEXT[] NOT NULL DEFAULT '{}',
    ADD CONSTRAINT source_link_domains_check
        CHECK ('' <> ALL (link_domains)
            AND array_to_string(link_domains, ' ', '*') ~ '^([a-z0-9-]+(\.[a-z0-9-]+)+( |$))*$');
