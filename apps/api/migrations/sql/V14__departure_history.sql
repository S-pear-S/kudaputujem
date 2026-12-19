-- =====================================================================================
-- Kuda putujem — V14: termin koji nestane ili se popuni ostaje u bazi
--
-- gone_at     = kad termin prvi put nije bio na sajtu; NULL dok je tu
-- sold_out_at = kad je agencija prvi put napisala da je popunjen; NULL dok ima mesta
--
-- Stanje se računa iz ova dva datuma i start_date, bez posebne kolone za status
-- (docs/design/funkcije-v1.md, 1.1). Ponude ugašene pre ove migracije ne dobijaju gone_at,
-- jer se ne zna kad su nestale.
-- =====================================================================================

ALTER TABLE departure
    ADD COLUMN gone_at TIMESTAMPTZ,
    ADD COLUMN sold_out_at TIMESTAMPTZ;

UPDATE departure SET sold_out_at = updated_at WHERE NOT is_available;
