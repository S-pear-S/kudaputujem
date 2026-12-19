-- =====================================================================================
-- Kuda putujem — V8: Kefalonija i Lassi
--
-- Kefalonije nije bilo u V2, pa je soleazur imao ponude bez destinacije, koje pretraga po
-- mestu i po Grčkoj ne nalazi. Lassi se u istom cenovniku javlja uz ime objekta.
-- Jonska ostrva nemaju svoju regiju u seedu: Krf, Zakintos i Lefkada su direktno pod
-- Grčkom, pa je i Kefalonija. Ista izmena je u db/seed/geo.yaml.
-- =====================================================================================

INSERT INTO destination (slug, parent_id, kind, name_sr, name_en, country_code, is_departure_hub, is_ski, popularity)
VALUES ('kefalonija', (SELECT id FROM destination WHERE slug = 'grcka'), 'ISLAND', 'Kefalonija', 'Kefalonia', 'GR', FALSE, FALSE, 80)
ON CONFLICT (slug) DO UPDATE SET parent_id = EXCLUDED.parent_id, kind = EXCLUDED.kind, name_sr = EXCLUDED.name_sr, name_en = EXCLUDED.name_en, is_departure_hub = EXCLUDED.is_departure_hub, is_ski = EXCLUDED.is_ski, popularity = EXCLUDED.popularity, updated_at = now();
INSERT INTO destination_alias (destination_id, source_id, raw_name, normalized, status)
VALUES ((SELECT id FROM destination WHERE slug = 'kefalonija'), NULL, 'Kefalonija', 'kefalonija', 'CONFIRMED')
ON CONFLICT (normalized, COALESCE(source_id, 0)) DO NOTHING;
INSERT INTO destination_alias (destination_id, source_id, raw_name, normalized, status)
VALUES ((SELECT id FROM destination WHERE slug = 'kefalonija'), NULL, 'Kefalonia', 'kefalonia', 'CONFIRMED')
ON CONFLICT (normalized, COALESCE(source_id, 0)) DO NOTHING;
INSERT INTO destination (slug, parent_id, kind, name_sr, name_en, country_code, is_departure_hub, is_ski, popularity)
VALUES ('lassi', (SELECT id FROM destination WHERE slug = 'kefalonija'), 'RESORT', 'Lassi', NULL, 'GR', FALSE, FALSE, 60)
ON CONFLICT (slug) DO UPDATE SET parent_id = EXCLUDED.parent_id, kind = EXCLUDED.kind, name_sr = EXCLUDED.name_sr, name_en = EXCLUDED.name_en, is_departure_hub = EXCLUDED.is_departure_hub, is_ski = EXCLUDED.is_ski, popularity = EXCLUDED.popularity, updated_at = now();
INSERT INTO destination_alias (destination_id, source_id, raw_name, normalized, status)
VALUES ((SELECT id FROM destination WHERE slug = 'lassi'), NULL, 'Lassi', 'lassi', 'CONFIRMED')
ON CONFLICT (normalized, COALESCE(source_id, 0)) DO NOTHING;

-- Aliasi koje je ingest već upisao kao nepoznate.
UPDATE destination_alias a
SET destination_id = d.id, status = 'CONFIRMED'
FROM destination d
WHERE a.status = 'PENDING'
  AND (a.normalized, d.slug) IN (
      ('kefalonija', 'kefalonija'), ('kefalonia', 'kefalonija'), ('lassi', 'lassi')
  );

-- Ranije upisane ponude. Sadržaj im se nije promenio, pa ih ingest ne bi ponovo razrešio.
-- Soleazur `external_id` počinje slugom destinacije iz cenovnika, pa ovde nema pogađanja.
UPDATE accommodation a
SET destination_id = d.id, updated_at = now()
FROM destination d, offer o, source s
WHERE d.slug = 'kefalonija'
  AND s.slug = 'soleazur-grcka'
  AND o.source_id = s.id
  AND o.external_id LIKE 'kefalonija-%'
  AND o.destination_id IS NULL
  AND a.id = o.accommodation_id
  AND a.destination_id IS NULL;

UPDATE offer o
SET destination_id = d.id, country_code = d.country_code, updated_at = now()
FROM destination d, source s
WHERE d.slug = 'kefalonija'
  AND s.slug = 'soleazur-grcka'
  AND o.source_id = s.id
  AND o.external_id LIKE 'kefalonija-%'
  AND o.destination_id IS NULL;
