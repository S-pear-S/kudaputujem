-- =====================================================================================
-- Kuda putujem — V12: norm_text() čita srpsku ćirilicu
--
-- Python normalize() od "Халкидики" pravi "halkidiki", a norm_text() je davao prazan tekst.
-- Isti spisak slova je u packages/travelcore/src/travelcore/normalize/text.py; da se ne raziđu
-- čuva apps/scrapers/tests/test_sql_parity.py.
--
-- Slova koja daju dva latinična idu kroz replace(), ostala kroz translate(). Velika slova se
-- navode posebno, jer lower() zavisi od jezika baze.
-- =====================================================================================

CREATE OR REPLACE FUNCTION norm_text(input text)
    RETURNS text
    LANGUAGE sql
    IMMUTABLE
    PARALLEL SAFE
    STRICT
AS $$
SELECT btrim(
    regexp_replace(
        lower(
            public.unaccent(
                'public.unaccent',
                translate(
                    replace(replace(replace(replace(replace(
                    replace(replace(replace(replace(replace(
                        input,
                        'đ', 'dj'), 'Đ', 'Dj'),
                        'ђ', 'dj'), 'Ђ', 'Dj'),
                        'љ', 'lj'), 'Љ', 'Lj'),
                        'њ', 'nj'), 'Њ', 'Nj'),
                        'џ', 'dz'), 'Џ', 'Dz'),
                    'абвгдежзијклмнопрстћуфхцчшАБВГДЕЖЗИЈКЛМНОПРСТЋУФХЦЧШ',
                    'abvgdezzijklmnoprstcufhccsABVGDEZZIJKLMNOPRSTCUFHCCS'
                )
            )
        ),
        '[^a-z0-9]+', ' ', 'g'
    )
);
$$;

-- Indeksi čuvaju rezultat stare funkcije, pa se prave ponovo.
REINDEX INDEX idx_destination_name_trgm;
REINDEX INDEX idx_accommodation_name_trgm;
REINDEX INDEX idx_offer_title_trgm;
