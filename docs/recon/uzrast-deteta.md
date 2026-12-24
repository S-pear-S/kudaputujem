# Uzrast deteta u cenovnicima srpskih agencija

Stanje 22.12.2026. Izvor: istraživanje javnih cenovnika i opštih uslova putovanja (OUP) 20 agencija koje je uradio planer (PORUKA 063,
Cowork), bez isključenih izvora. Citati su kratki i prepisani iz te poruke; stranice ovde nisu ponovo preuzimane (živo skrepovanje je
zabranjeno dok vlasnik ne potvrdi domen i kontakt).

## Gornja granica

| Agencija | Kako piše | Kako čitamo |
|---|---|---|
| većina | "2-12" ili "do 12", bez objašnjenja | najviše 11 (podrazumevano, `EXCLUSIVE`) |
| olympic.rs | "dete (2 - 11)", "odrasla osoba (12+)" | jedino izričito pravilo; "2-11" sa EXCLUSIVE daje 10, pa je ovaj izvor kandidat za `INCLUSIVE` kad dobije adapter |
| euroturs | "4 do 9,99" | doslovno: najviše 9 |
| travelland | "0 do 17,99" | doslovno: najviše 17 |
| grandtours | granica 10, ne 12 | "do 10": najviše 9 |

Univerzalnog pisanog pravila nema. Stil ",99" znači "do navršenih N".

## Dan na koji se računa uzrast

* Zajednički OUP šablon (euroturs, plana, online travel, amos, olympic, felix): uzrast na dan početka putovanja (`DEPARTURE`).
* Izuzetak travelland: i dan napuštanja hotela ili povratnog leta, što je strože (`RETURN`).

## Odluka

ADR 0006, tačka 32: "do N" i "2-N" su najviše N-1, uzrast na dan polaska; oba se čuvaju po izvoru (`source.child_age_upper`,
`source.child_age_on`, migracija 0027) i menja ih vlasnik baze. Kod izvora sa danom povratka dete na granici plaća kao odrasli, uz napomenu na kartici.

## Uključeni izvori

Šta sajt kaže i kad je to gledano je beleška u `source.child_age_verdict`. Izvor radi i bez nje (migracija 0037): važi podrazumevano
pravilo, a stanje izvora i `travelapi.review` pokazuju podsetnik.

| Izvor | Verdikt | Na osnovu čega |
|---|---|---|
| soleazur-grcka | `NOT_STATED`, 24.12.2026. | sačuvana strana i `docs/recon` ne pominju decu; odeljak OUP o deci nije čitan |
| oktopod-grcka | `NOT_STATED`, 24.12.2026. | sačuvana strana i `docs/recon` ne pominju decu |

To govori samo o onome što je sačuvano. Oba treba proveriti na sajtu kad živo čitanje bude dozvoljeno; ako pravilo postoji,
nova migracija upisuje `STATED` i pravilo.
