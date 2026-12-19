# Odluke vlasnika o normalizaciji, 19. decembra 2026

Odgovori na sest pitanja iz `docs/design/normalizacija-v1.md`, odeljak 9. Pravilo iznad svega ostaje: pogresno spojen hotel je gori od
duplikata.

1. **Hoteli se spajaju samo po sigurnim pravilima** iz odeljka 4.4 tog dokumenta. Slicnost imena samo predlaze, nikad ne spaja sama.
2. **Prag slicnosti za mesta ostaje 0,82.**
3. **Sporna spajanja potvrdjuje vlasnik.**
4. **Potvrda ide kroz komandu u terminalu**, a kasnije kroz admin stranu.
5. **Model sme da dobije imena sa sajtova, samo kao predlog.** Predlog ide u red za potvrdu i nikad se ne primenjuje sam. Vaze ogranicenja iz odeljka 7.
6. **Sve vrste all inclusive usluge su pod istim filterom**, a u redu stoji tacan tekst agencije.

## Stanje 19.12.2026.

| Odluka | U kodu |
|---|---|
| 1, vrsta, zvezdice i nepoznato mesto | uradjeno; dopuna ADR 0003 |
| 1, ime od jedne reci ("Marija", "Vila Marija") samo predlaze | uradjeno. Izuzetak: isti izvor istim punim imenom u istom mestu zove isti objekat, jer jedan smestaj stize kao vise ponuda |
| 1, slicnost samo predlaze | uradjeno (V15): od 0,90 u istom mestu pravi predlog u `accommodation_proposal`; predlaze se i isto ime druge vrste ili zvezdica |
| 2 | vec vazi |
| 3 i 4 | uradjeno (V16): `cd apps/api && python -m travelapi.review`; potvrda odmah ispravlja i vec upisane ponude, odbijeno se vise ne nudi. Admin strana nije |
| 5 | nije; uz to treba izuzetak u pravilu 7 u `apps/scrapers/CLAUDE.md` |
| 6 | nije; tacan tekst usluge se ne cuva |
