-- =====================================================================================
-- Kuda putujem — V6: mesta Sitonije pod Sitonijom
--
-- V2 je ova mesta stavila direktno pod Halkidiki, pored Sitonije umesto ispod nje, pa ih
-- pretraga po Sitoniji nije nalazila. Sitonija ostaje pod Halkidikijem.
-- Ista izmena je u db/seed/geo.yaml. V2 je primenjena i ne menja se.
-- =====================================================================================

UPDATE destination
SET parent_id  = (SELECT id FROM destination WHERE slug = 'sitonija'),
    updated_at = now()
WHERE slug IN ('neos-marmaras', 'nikiti', 'sarti', 'toroni', 'vurvuru');
