-- =====================================================================================
-- Kuda putujem — V7: verdikti dozvole za soleazur i oktopod
--
-- Odluka vlasnika od 19.12.2026. Izvor svakog verdikta:
--
--   soleazur-grcka
--     uslovi: https://soleazur.rs/oup
--     robots: robots.txt postoji, "User-agent: *" i prazan "Disallow:" (pročitano 19.12.2026)
--   oktopod-grcka
--     uslovi: uslovi korišćenja sajta NISU NAĐENI, pa je tos_url NULL
--     robots: robots.txt vraća 4xx na www.oktopod.rs i oktopod.rs, što je po RFC 9309
--             dozvola (ALLOW_NO_ROBOTS)
--
-- Uključen izvor NE znači živo skrepovanje. Ono ostaje zabranjeno dok nema domena i
-- kontakt adrese za User-Agent (CLAUDE.md, odeljak 3, pravilo 2).
-- =====================================================================================

UPDATE source AS s
SET acquisition_mode  = 'HTML',
    tos_verdict       = 'ALLOW_WITH_CONDITIONS',
    tos_checked_at    = '2026-12-19 00:00:00+01',
    tos_url           = v.tos_url,
    tos_rights        = jsonb_build_object(
        'atribucija', 'vidljivo ime agencije i link na original',
        'kes_i_sopstvena_baza', 'uslovi ne govore; cuvamo samo cinjenice (cena, termin, smestaj)',
        'slike', 'ne preuzimamo i ne prikazujemo njihove slike',
        'komercijalna_upotreba', 'uslovi ne govore'
    ),
    robots_verdict    = v.robots_verdict,
    robots_checked_at = '2026-12-19 00:00:00+01',
    is_enabled        = TRUE,
    updated_at        = now()
FROM (VALUES
    ('soleazur-grcka', 'ALLOW_EXPLICIT', 'https://soleazur.rs/oup'),
    ('oktopod-grcka', 'ALLOW_NO_ROBOTS', NULL)
) AS v (slug, robots_verdict, tos_url)
WHERE s.slug = v.slug;
