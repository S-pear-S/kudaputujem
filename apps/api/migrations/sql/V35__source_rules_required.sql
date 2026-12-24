-- Izvor ne moze da bude ukljucen dok neko izricito ne upise pravilo za uzrast deteta i najmanji broj
-- ponuda u krugu (ZADATAK 153). Do sada su vazile podrazumevane vrednosti, a da to niko ne primeti:
-- "do 12" kao najvise 11 na dan polaska, i dobar krug vec sa jednom ponudom.
--
-- child_age_verdict:
--   UNKNOWN     nije gledano (podrazumevano); izvor ne moze da se ukljuci
--   STATED      sajt navodi pravilo, a child_age_upper i child_age_on su ga prepisali
--   NOT_STATED  sajt ne navodi; ostaju EXCLUSIVE i DEPARTURE, pa se cena racuna kao i do sada
ALTER TABLE source
    ADD COLUMN child_age_verdict    TEXT NOT NULL DEFAULT 'UNKNOWN',
    ADD COLUMN child_age_checked_at TIMESTAMPTZ,
    ALTER COLUMN expected_min_items DROP DEFAULT,
    ALTER COLUMN expected_min_items DROP NOT NULL;

-- Sacuvane strane i docs/recon za ova dva izvora ne pominju decu ni uzrast.
UPDATE source
SET child_age_verdict = 'NOT_STATED', child_age_checked_at = '2026-12-24 00:00:00+01'
WHERE slug IN ('soleazur-grcka', 'oktopod-grcka')
  AND child_age_upper = 'EXCLUSIVE' AND child_age_on = 'DEPARTURE';

-- Svaki drugi vec ukljucen izvor ostaje ukljucen, sa istim racunom. Vrednost koja nije podrazumevana
-- neko je vec svesno upisao.
UPDATE source
SET child_age_verdict = CASE WHEN child_age_upper = 'EXCLUSIVE' AND child_age_on = 'DEPARTURE'
                             THEN 'NOT_STATED' ELSE 'STATED' END,
    child_age_checked_at = now()
WHERE is_enabled AND child_age_verdict = 'UNKNOWN';
UPDATE source SET expected_min_items = 1 WHERE is_enabled AND expected_min_items < 1;

-- Kod iskljucenog se jedinica ne razlikuje od podrazumevane, pa mora da se upise ponovo. Isto vazi
-- za uzrast koji nije podrazumevan: ostaje, a potvrdjuje se pri ukljucivanju.
UPDATE source SET expected_min_items = NULL WHERE NOT is_enabled AND expected_min_items <= 1;

ALTER TABLE source
    ADD CONSTRAINT ck_source_child_age_verdict
        CHECK (child_age_verdict IN ('UNKNOWN', 'STATED', 'NOT_STATED')),
    -- "Ne navodi" uz drugacije pravilo znaci da je pravilo pogadjano.
    ADD CONSTRAINT ck_source_child_age_not_stated CHECK (
        child_age_verdict <> 'NOT_STATED'
        OR (child_age_upper = 'EXCLUSIVE' AND child_age_on = 'DEPARTURE')
    ),
    ADD CONSTRAINT ck_source_expected_min_items CHECK (expected_min_items >= 1),
    ADD CONSTRAINT ck_source_enabled_requires_rules CHECK (
        NOT is_enabled
        OR (
            child_age_verdict <> 'UNKNOWN'
            AND child_age_checked_at IS NOT NULL
            AND expected_min_items IS NOT NULL
        )
    );
