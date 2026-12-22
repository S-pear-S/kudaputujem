-- Pravilo uzrasta deteta po izvoru (ADR 0006 tacka 32, PORUKA 063).
-- child_age_upper: kako se cita napisana granica "do N" i "2-N"; EXCLUSIVE je najvise N-1.
-- child_age_on: dan na koji izvor racuna uzrast; RETURN znaci da dete moze napuniti godine
-- tokom boravka, pa pretraga takvo dete na granici racuna po starijem uzrastu.
-- Vrednosti prate travelcore.enums (ChildAgeUpper, ChildAgeOn). Menja ih samo vlasnik baze.
ALTER TABLE source
    ADD COLUMN child_age_upper TEXT NOT NULL DEFAULT 'EXCLUSIVE',
    ADD COLUMN child_age_on    TEXT NOT NULL DEFAULT 'DEPARTURE',
    ADD CONSTRAINT ck_source_child_age_upper CHECK (child_age_upper IN ('EXCLUSIVE', 'INCLUSIVE')),
    ADD CONSTRAINT ck_source_child_age_on CHECK (child_age_on IN ('DEPARTURE', 'RETURN'));
