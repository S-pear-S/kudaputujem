-- =====================================================================================
-- Kuda putujem — V20: smeštaj pamti sa kojim je spojen
--
-- Link na rezultate nosi `accommodation.id`. Posle spajanja stari red nema ponuda, pa bi sačuvan
-- link dao prazan rezultat. Kolona uvek pokazuje na poslednji smeštaj u nizu, nikad na spojen.
-- =====================================================================================

ALTER TABLE accommodation ADD COLUMN merged_into_id BIGINT
    REFERENCES accommodation (id) ON DELETE SET NULL;
ALTER TABLE accommodation ADD CONSTRAINT accommodation_merged_into_check
    CHECK (merged_into_id <> id);
CREATE INDEX idx_accommodation_merged_into ON accommodation (merged_into_id)
    WHERE merged_into_id IS NOT NULL;

-- Spajanja koja je vlasnik već potvrdio. Ona posle unosa mesta nisu nigde zapisana.
WITH RECURSIVE joined AS (
    SELECT accommodation_id AS id, candidate_id AS into_id
    FROM accommodation_proposal WHERE status = 'CONFIRMED'
    UNION
    SELECT joined.id, p.candidate_id
    FROM joined JOIN accommodation_proposal p
        ON p.accommodation_id = joined.into_id AND p.status = 'CONFIRMED'
)
UPDATE accommodation a SET merged_into_id = joined.into_id
FROM joined
WHERE a.id = joined.id AND joined.into_id <> a.id
  AND NOT EXISTS (
      SELECT 1 FROM accommodation_proposal p
      WHERE p.accommodation_id = joined.into_id AND p.status = 'CONFIRMED'
  );
