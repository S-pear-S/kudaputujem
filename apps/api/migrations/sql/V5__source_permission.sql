-- =====================================================================================
-- Kuda putujem — V5: dozvola izvora kao podatak
--
-- Izvor ne može da bude uključen dok nisu pročitani uslovi korišćenja i robots.txt, oba
-- sa datumom. To čuva baza, ne kod: CHECK ck_source_enabled_requires_permission.
-- FEED izvor ne traži robots verdikt, jer se sajt ne obilazi.
--
-- Postojeći izvori se ovde GASE, jer im uslovi nisu pročitani. Verdikti se ne upisuju
-- unapred; izvor se uključuje tek posle stvarne provere.
--
-- Vrednosti u CHECK ograničenjima prate travelcore.enums (AcquisitionMode, RobotsVerdict,
-- TosVerdict) i menjaju se zajedno sa njima.
-- =====================================================================================

ALTER TABLE source
    ADD COLUMN acquisition_mode  TEXT        NOT NULL DEFAULT 'HTML',
    ADD COLUMN robots_verdict    TEXT        NOT NULL DEFAULT 'UNKNOWN',
    ADD COLUMN robots_checked_at TIMESTAMPTZ,
    ADD COLUMN tos_verdict       TEXT        NOT NULL DEFAULT 'UNKNOWN',
    ADD COLUMN tos_checked_at    TIMESTAMPTZ,
    ADD COLUMN tos_url           TEXT,
    ADD COLUMN tos_rights        JSONB       NOT NULL DEFAULT '{}'::jsonb,
    ALTER COLUMN is_enabled SET DEFAULT FALSE;

COMMENT ON COLUMN source.tos_rights IS
    'Prava iz uslova korišćenja, po pitanju (blok R06-8.11). Ključevi: '
    'atribucija (da li se traži i tačan tekst), '
    'kes_i_sopstvena_baza (trajanje keša i pravo na sopstvenu bazu), '
    'slike (preuzimanje i prikaz slika), '
    'komercijalna_upotreba (da li je dozvoljena). '
    'Ključ koji nedostaje znači da to pitanje nije razrešeno.';

UPDATE source SET is_enabled = FALSE, updated_at = now() WHERE is_enabled;

ALTER TABLE source
    ADD CONSTRAINT ck_source_acquisition_mode
        CHECK (acquisition_mode IN ('FEED', 'HTML', 'BROWSER', 'SUBMITTED')),
    ADD CONSTRAINT ck_source_robots_verdict
        CHECK (robots_verdict IN ('UNKNOWN', 'ALLOW_EXPLICIT', 'ALLOW_NO_ROBOTS', 'DENY')),
    ADD CONSTRAINT ck_source_tos_verdict
        CHECK (tos_verdict IN ('UNKNOWN', 'ALLOW', 'ALLOW_WITH_CONDITIONS', 'DENY'));

ALTER TABLE source
    ADD CONSTRAINT ck_source_enabled_requires_permission CHECK (
        NOT is_enabled
        OR (
            tos_verdict IN ('ALLOW', 'ALLOW_WITH_CONDITIONS')
            AND tos_checked_at IS NOT NULL
            AND (
                acquisition_mode = 'FEED'
                OR (
                    robots_verdict IN ('ALLOW_EXPLICIT', 'ALLOW_NO_ROBOTS')
                    AND robots_checked_at IS NOT NULL
                )
            )
        )
    );
