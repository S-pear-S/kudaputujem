-- Poslednje stanje izvora za koje je poslata uzbuna (docs/design/osvezavanje-v1.md, odeljak 5.1).
-- Ista uzbuna se ne šalje ponovo dok se stanje ne promeni. Prazno znači da problema nema.
ALTER TABLE source ADD COLUMN alert_state TEXT;
GRANT UPDATE (alert_state) ON source TO kudaputujem_api;
