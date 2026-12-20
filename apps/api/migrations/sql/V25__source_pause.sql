-- Pauza izvora posle 403, 429 ili `Retry-After` (docs/design/osvezavanje-v1.md, odeljak 5.1).
-- `paused_until` ostaje i kad prođe, do sledećeg kruga: dotle se ne zna da li nas sajt opet prima.
ALTER TABLE source
    ADD COLUMN paused_until  TIMESTAMPTZ,
    ADD COLUMN pause_reason  TEXT,
    -- Odbijanja zaredom; svako sledeće udvostručuje pauzu. Dobar krug ga vraća na nulu.
    ADD COLUMN blocked_times INT NOT NULL DEFAULT 0 CHECK (blocked_times >= 0),
    ADD CONSTRAINT ck_source_pause_has_reason CHECK ((paused_until IS NULL) = (pause_reason IS NULL));
GRANT UPDATE (paused_until, pause_reason, blocked_times) ON source TO kudaputujem_api;
