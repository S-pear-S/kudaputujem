# Primi pa označi

Status: odluka vlasnika od 24.12.2026. (ADR 0006, tačke 39 do 42). Popis je napravljen čitanjem koda istog dana.

**Pravilo.** Još jedan izvor vredi više od svakog detalja. Što ne staje u naš oblik se prima, označi i normalizuje kasnije; pre se menja baza ili čitanje nego što se
agencija odbije. Granica je jedna: **pogrešna cena se ne prikazuje kao tačna.** Zato se nesiguran broj izostavlja i broji, a ne pogađa.

Odluke: **ostaje** (pogrešna cena, bezbednost ili pravo), **oznaka** (prima se, uz upozorenje; ★ je urađeno u zadatku 159), **vlasnik** (traži odluku).

| Gde | Šta se odbacuje ili zaustavlja | Zašto | Odluka |
|---|---|---|---|
| **Agencija** | uslovi ili `robots.txt` zabranjuju, bez dozvole u bazi (V5), captcha, login, devet isključenih | pravo | ostaje |
| | nema pravila za uzrast ili najmanjeg broja ponuda | bilo je u V35 | oznaka, zadatak 158 |
| | prvi krug sa više od 10% ponuda bez cene ili nepročitanih ćelija | ne zna se da li je kvar ili sajt takav | **vlasnik** (1) |
| | izvor bez dobrog kruga 96 h nestaje iz pretrage | stara cena nije tačna | ostaje |
| **Strana** | 403, 429, `Retry-After`: pauza izvora | sajt nas odbija | ostaje |
| | greška servera, veća od 10 MB | nema šta da se čita; ranije ponude ostaju | ostaje |
| | strana koju adapter ne ume da pročita je obarala **ceo krug** | jedan izuzetak | oznaka ★: strana se računa kao pala |
| | Oktopod: naslov bez mesta, strana je nestajala bez traga | nema kose crte | oznaka ★: ponuda bez mesta |
| **Krug** | pola ponuda ili termina, cena promenjena za 50%, valuta nestala | pokvaren adapter | ostaje; vlasnik potvrđuje sa `--force` |
| | trajanje preko `max_run_minutes`, više od 20% palih strana | sajt ili adapter ne radi | ostaje |
| **Ponuda** | link ne vodi na sajt agencije | bezbednost | ostaje |
| | predug opis, napomena, previše slika ili stavki, prevelika sirova polja | veličina baze i odgovora | oznaka ★: skraćuje se |
| | predug naslov, ime, oznaka; preko granice broja termina, cena ili doplata | nije prava ponuda, a račun bi trajao | ostaje |
| | jedna cena preko 50.000 € odbija celu ponudu | verovatno je valuta pogrešna, pa su i ostale cene sumnjive | ostaje |
| | ista oznaka dva puta u krugu | druga bi obrisala prvu | oznaka (postoji) |
| | nepoznato mesto; hotel koji liči na postojeći | pogrešno spajanje je gore | oznaka (postoji), odlučuje se u `review` |
| | aranžman bez smeštaja ili bez termina | naš model to traži | **vlasnik** (2) |
| **Termin** | kolona bez čitljivog datuma | datum se ne pogađa | ostaje, broji se |
| | nemoguć datum ili broj noći je obarao ceo krug | izuzetak u modelu | oznaka ★: kolona se broji, ostale se primaju |
| | duži od 60 noći | granica u modelu i bazi | ostaje dok se takav ne pojavi, pa se menja granica |
| | isti datumi i polazak dva puta | ne zna se koja cena važi | ostaje; adapter ih razdvaja |
| **Cena** | dva broja u ćeliji, slovo umesto cifre, nula, valuta koju ne čitamo | ne zna se iznos | ostaje, broji se |
| | red bez čitljivog kapaciteta ili broja plativih osoba | zbir za putnike bi bio pogrešan | ostaje, broji se |
| | red bez imena objekta: kod Sole Azura su sobe ispod njega išle **prethodnom hotelu** | pogrešan hotel | ispravljeno ★: broji se |
| | cena druge tabele za isti termin, višak cena u ćeliji | ne zna se čija je | ostaje, broji se |
| **Doplata** | bez iznosa, valute ili mesta plaćanja | ukupno se ne zna | oznaka (postoji): stoji uz cenu |
| | negativan iznos | nije doplata | ostaje; strana se računa kao pala |
| **Baza** | CHECK nad cenom, kapacitetom, uzrastom i valutom | poslednja brana od pogrešne cene | ostaje |

**Odluke za vlasnika**, nijedna ne žuri pre prve prave agencije:

1. **Prvi krug nove agencije.** Danas se ne upisuje ništa ako preko 10% ponuda nema cenu, npr. "na upit". Predlog: prvi krug se upisuje uz upozorenje, a prag važi od drugog.
2. **Ponude bez smeštaja ili bez termina** (izleti, "polasci po dogovoru"). Predlog: primiti ih kad se pojavi prva agencija koja ih ima, uz izmenu modela i prikaza.

## Sirova polja

`offer.raw_attributes` (JSONB) čuva ono što agencija navodi, a nema mesto u našem modelu, da se kasnije normalizuje bez novog čitanja sajta.

* Najviše 10.000 bajtova po ponudi. Preko toga se polje izostavlja uz upozorenje, a ponuda se upisuje.
* Mejl i telefon se pri upisu zamenjuju sa `[kontakt]`. Imena ljudi program ne prepoznaje, pa ih adapter ne sme ni staviti.
* Nije ni u jednom odgovoru javnog API-ja; to čuva test nad šemom.
* Ulazi u otisak ponude, pa se promena vidi kao izmena. Zato se tu ne stavlja ništa što se menja pri svakom čitanju (vreme, brojač poseta).
