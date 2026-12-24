-- Obavezne doplate u ceni (docs/design/cena-sa-doplatama-v1.md, odeljak 4).
-- `total_amount` ostaje cena agencije bez doplata, a `total_rsd` i `per_person_rsd` od sada sadrze
-- i poznate obavezne doplate. Postojeci redovi dobijaju nule, pa im se cena ne menja; doplate u njih
-- ulaze kad se ponuda ponovo upise ili kad vlasnik pokrene `python -m travelapi.pricing.price_index`.
--
-- Prava: ovlascenja nad tabelom (V21, V29, V30) vaze i za nove kolone.
ALTER TABLE departure_price_index
    -- Poznate doplate u valuti ponude, za ceo sastav i ceo boravak.
    ADD COLUMN surcharge_amount    NUMERIC(12, 2) NOT NULL DEFAULT 0,
    -- Doplate u drugim valutama: {"USD": {"amount": "30.00", "rate": "100.123456"}}. Kurs je `null`
    -- kad ga nema; takva doplata ne ulazi u zbir, a red nosi `surcharges_unknown`.
    ADD COLUMN surcharge_other     JSONB          NOT NULL DEFAULT '{}'::jsonb,
    -- Njihov zbir u dinarima, nezaokruzen (dve decimale iznosa i sest decimala kursa).
    ADD COLUMN surcharge_other_rsd NUMERIC(20, 8) NOT NULL DEFAULT 0,
    -- Bar jedna obavezna doplata nije u zbiru: nema iznosa ili kursa, ili se ne zna sta zamenjuje.
    ADD COLUMN surcharges_unknown  BOOLEAN        NOT NULL DEFAULT FALSE;

-- Ako neki postojeci red krsi pravilo, migracija staje i ime ogranicenja pise u gresci (kao V17).
-- Tada se prvo pokrene `python -m travelapi.pricing.price_index` pod starom verzijom.
ALTER TABLE departure_price_index
    ADD CONSTRAINT departure_price_index_surcharge_amount_check CHECK (surcharge_amount >= 0),
    ADD CONSTRAINT departure_price_index_surcharge_other_check
        CHECK (jsonb_typeof(surcharge_other) = 'object'),
    ADD CONSTRAINT departure_price_index_surcharge_other_rsd_check CHECK (
        surcharge_other_rsd >= 0
        AND (surcharge_other_rsd > 0) = jsonb_path_exists(surcharge_other, '$.*.rate ? (@ != null)')
    ),
    -- Doplata bez kursa ne sme da ostane bez oznake.
    ADD CONSTRAINT departure_price_index_surcharges_unknown_check CHECK (
        surcharges_unknown OR NOT jsonb_path_exists(surcharge_other, '$.*.rate ? (@ == null)')
    ),
    -- Iznos po kom se redja, filtrira i prikazuje je tacno zbir svojih delova.
    ADD CONSTRAINT departure_price_index_total_rsd_sum_check CHECK (
        total_rsd = round((total_amount + surcharge_amount) * fx_rate + surcharge_other_rsd, 2)
    );
