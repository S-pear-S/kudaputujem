-- =====================================================================================
-- Kuda putujem — V17: kurs u indeksu cena i ograničenja nad cenama i terminima
--
-- Pravila i razlozi: docs/design/search-v2.md, odeljci 6 i 7. Enum vrednosti prate
-- travelcore.enums i menjaju se zajedno sa njima.
--
-- U indeksu važi jedan kurs po valuti. Postojeći redovi dobijaju poslednji kurs iz baze, a kad ga
-- nema, kurs kojim je preračunat najveći iznos te valute (rezervni kurs ima dve decimale, pa
-- zaokruživanje na četiri vraća tačno njega). Zatim se svi redovi valute preračunaju.
--
-- Ako neki postojeći red krši pravilo, migracija staje i ime ograničenja piše u grešci. Red se
-- tada ispravlja na izvoru, ne sklanja se ograničenje.
-- =====================================================================================

-- ------------------------------------------------------------------ kurs u indeksu

ALTER TABLE exchange_rate
    ADD CONSTRAINT exchange_rate_rate_check CHECK (rate_rsd > 0);

ALTER TABLE departure_price_index
    ADD COLUMN fx_rate   NUMERIC(12, 6),
    ADD COLUMN fx_date   DATE,
    ADD COLUMN fx_source TEXT;

UPDATE departure_price_index i SET
    fx_rate = r.rate, fx_date = r.rate_date, fx_source = r.source,
    total_rsd = round(i.total_amount * r.rate, 2),
    per_person_rsd = round(round(i.total_amount * r.rate, 2) / i.pax, 2)
FROM (
    SELECT c.currency,
           CASE WHEN c.currency = 'RSD' THEN 1 ELSE COALESCE(e.rate_rsd, c.implied) END AS rate,
           CASE WHEN c.currency <> 'RSD' THEN e.rate_date END AS rate_date,
           CASE WHEN c.currency = 'RSD' THEN 'NONE'
                WHEN e.rate_rsd IS NOT NULL THEN 'NBS'
                ELSE 'FALLBACK' END AS source
    FROM (
        SELECT DISTINCT ON (currency) currency, round(total_rsd / total_amount, 4) AS implied
        FROM departure_price_index WHERE total_amount > 0
        ORDER BY currency, total_amount DESC
    ) c
    LEFT JOIN LATERAL (
        SELECT rate_rsd, rate_date FROM exchange_rate x
        WHERE x.currency = c.currency ORDER BY rate_date DESC LIMIT 1
    ) e ON TRUE
) r
WHERE r.currency = i.currency;

ALTER TABLE departure_price_index
    ALTER COLUMN fx_rate SET NOT NULL,
    ALTER COLUMN fx_source SET NOT NULL;

-- Kurs koji važi za valutu čita se pri svakom upisu ponude.
CREATE INDEX idx_dpi_currency ON departure_price_index (currency);

-- ------------------------------------------------------------------ ograničenja

ALTER TABLE departure
    ADD CONSTRAINT departure_dates_check CHECK (end_date >= start_date),
    ADD CONSTRAINT departure_nights_check CHECK (nights BETWEEN 0 AND 60),
    ADD CONSTRAINT departure_min_price_check CHECK (min_price > 0),
    ADD CONSTRAINT departure_min_price_rsd_check CHECK (min_price_rsd > 0),
    ADD CONSTRAINT departure_seats_left_check CHECK (seats_left >= 0),
    ADD CONSTRAINT departure_currency_check CHECK (currency ~ '^[A-Z]{3}$'),
    ADD CONSTRAINT departure_transport_type_check CHECK (
        transport_type IN ('BUS', 'PLANE', 'TRAIN', 'FERRY', 'MINIVAN', 'OWN', 'NONE')
    ),
    ADD CONSTRAINT departure_board_type_check CHECK (
        board_type IN ('RO', 'BB', 'HB', 'FB', 'AI', 'UAI', 'NONE')
    );

-- Nula je dozvoljena samo za dete i bebu: besplatno dete je stvarna ponuda.
ALTER TABLE price_option
    ADD CONSTRAINT price_option_amount_check CHECK (
        amount > 0 OR (amount = 0 AND slot IN ('CHILD', 'INFANT'))
    ),
    ADD CONSTRAINT price_option_amount_rsd_check CHECK (amount_rsd > 0),
    ADD CONSTRAINT price_option_original_amount_check CHECK (original_amount > 0),
    ADD CONSTRAINT price_option_child_age_check CHECK (
        (child_age_from IS NULL AND child_age_to IS NULL)
        OR (
            slot IN ('CHILD', 'INFANT')
            AND COALESCE(child_age_from, 0) BETWEEN 0 AND 17
            AND COALESCE(child_age_to, 17) BETWEEN 0 AND 17
            AND COALESCE(child_age_from, 0) <= COALESCE(child_age_to, 17)
        )
    ),
    -- Nepoznata osnova pada na svom ograničenju, pa se ovde gleda samo da li je po jedinici.
    ADD CONSTRAINT price_option_unit_basis_check CHECK (
        (slot = 'UNIT') = (pricing_basis IN ('PER_UNIT_PER_STAY', 'PER_UNIT_PER_NIGHT'))
    ),
    ADD CONSTRAINT price_option_min_stay_nights_check CHECK (min_stay_nights >= 1),
    ADD CONSTRAINT price_option_currency_check CHECK (currency ~ '^[A-Z]{3}$'),
    ADD CONSTRAINT price_option_slot_check CHECK (
        slot IN ('ADULT', 'CHILD', 'INFANT', 'EXTRA_BED', 'UNIT', 'SINGLE_SUPPLEMENT')
    ),
    ADD CONSTRAINT price_option_pricing_basis_check CHECK (
        pricing_basis IN ('PER_PERSON_PER_STAY', 'PER_PERSON_PER_NIGHT',
                          'PER_UNIT_PER_STAY', 'PER_UNIT_PER_NIGHT')
    ),
    ADD CONSTRAINT price_option_board_type_check CHECK (
        board_type IN ('RO', 'BB', 'HB', 'FB', 'AI', 'UAI', 'NONE')
    );

ALTER TABLE departure_price_index
    ADD CONSTRAINT departure_price_index_pax_check CHECK (pax BETWEEN 1 AND 8),
    ADD CONSTRAINT departure_price_index_rooms_used_check
        CHECK (rooms_used BETWEEN 1 AND 6),
    ADD CONSTRAINT departure_price_index_total_amount_check CHECK (total_amount > 0),
    ADD CONSTRAINT departure_price_index_total_rsd_check CHECK (total_rsd > 0),
    ADD CONSTRAINT departure_price_index_per_person_rsd_check
        CHECK (per_person_rsd > 0),
    ADD CONSTRAINT departure_price_index_fx_rate_check CHECK (fx_rate > 0),
    ADD CONSTRAINT departure_price_index_fx_source_check
        CHECK (fx_source IN ('NBS', 'FALLBACK', 'NONE')),
    ADD CONSTRAINT departure_price_index_fx_date_check
        CHECK ((fx_source = 'NBS') = (fx_date IS NOT NULL)),
    ADD CONSTRAINT departure_price_index_fx_none_check
        CHECK (fx_source <> 'NONE' OR (currency = 'RSD' AND fx_rate = 1));

ALTER TABLE surcharge
    ADD CONSTRAINT surcharge_amount_check CHECK (amount >= 0),
    ADD CONSTRAINT surcharge_amount_currency_check
        CHECK (amount IS NULL OR currency IS NOT NULL),
    ADD CONSTRAINT surcharge_kind_check CHECK (kind IN ('MANDATORY', 'OPTIONAL')),
    ADD CONSTRAINT surcharge_unit_check CHECK (
        unit IN ('PER_PERSON', 'PER_PERSON_PER_NIGHT', 'PER_UNIT', 'PER_UNIT_PER_NIGHT',
                 'PER_BOOKING')
    ),
    ADD CONSTRAINT surcharge_payable_check
        CHECK (payable IN ('IN_ADVANCE', 'ON_SITE')),
    ADD CONSTRAINT surcharge_code_check CHECK (
        code IN ('TOURIST_TAX', 'INSURANCE', 'TRANSPORT', 'FUEL', 'LOCAL_FEE',
                 'RESERVATION_FEE', 'OTHER')
    );
