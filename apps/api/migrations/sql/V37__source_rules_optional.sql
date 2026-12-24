-- Izvor moze da se ukljuci i bez pravila za uzrast deteta i bez najmanjeg broja ponuda (ZADATAK 158).
-- V35 je to trazila; vlasnik je 24.12.2026. odlucio da je jos jedan izvor vazniji od tog detalja.
-- Kolone i verdikt ostaju kao beleska: bez pravila vazi "do 12" kao najvise 11 na dan polaska, a bez
-- najmanjeg broja dovoljna je jedna ponuda. Uslov za dozvolu (V5) se ne menja.
ALTER TABLE source DROP CONSTRAINT ck_source_enabled_requires_rules;
