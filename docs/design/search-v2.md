# Pretraga v2: deca i broj soba

Status: predlog, čeka pregled. Prekretnica M2 (`docs/PLAN.md`), nastavak `docs/design/search-v1.md`.
Oznake: **[VLASNIK]** menja šta korisnik vidi i traži odluku; **[TEH]** je tehničko.

## 1. Predlog u kratkom

1. **[TEH]** Samo odrasli, bez zadatog broja soba: ostaje današnji indeks, ništa se ne menja.
2. **[TEH]** Sa decom ili brojem soba: solver računa tačnu cenu za **sve** termine koji prođu filtere, pa
   se sortira po toj ceni (varijanta c). Indeks se ne širi.
3. **Nijedan adapter danas ne čita dečju cenu.** Dok je ne čita, dete se računa kao odrasli. Pretraga v2
   to mora da kaže korisniku, inače cena izgleda tačnije nego što jeste (odeljak 5).
4. **[VLASNIK]** Pet odluka je u odeljku 9.

## 2. Šta danas imamo

Mereno 19.12.2026 nad oba fixture-a: 8 ponuda, 20 termina, 51 red cena, 116 redova indeksa.

* Svih 51 cena su za odraslog (`slot = ADULT`). Redova `CHILD`, `INFANT` i `EXTRA_BED` nema.
* Solver ume decu i broj soba (`Party.child_ages`, `Party.rooms`), ali pretraga ga za to ne poziva.
* Dečja cena u solveru važi samo na pomoćnom ležaju; u osnovnom dete plaća kao odrasli. Oktopod
  pomoćne ležaje ne prenosi (`capacity_extra` je uvek 0), pa mu dečja cena ne bi ni bila primenjena.

## 3. Varijante

**(a) Širi indeks.** Pri upisu se računa i čuva cena za svaki sastav: odrasli, deca po uzrastu, broj soba.

**(b) Indeks za odrasle, pa solver za stranicu.** Termini se filtriraju i sortiraju po ceni za odrasle,
a tačna cena se računa samo za 20 prikazanih. To je stara zamisao (CLAUDE.md 4.7).

**(c) Solver za sve kandidate.** SQL primeni filtere (odredište, datumi, prevoz, usluga), učita cene tih
termina, solver izračuna svaki, pa se bira najjeftiniji termin ponude, sortira i seče stranica.

| | (a) širi indeks | (b) solver za stranicu | (c) solver za kandidate |
|---|---|---|---|
| Redova po terminu | 88 bez dečjih cena; 683 sa tri uzrasna razreda | 5,8 (kao danas) | 5,8 (kao danas) |
| Sortiranje po ceni | tačno | **netačno** | tačno |
| Ponude koje nestanu | nijedna | **5 od 18 termina** za 2 odrasla i dete | nijedna |
| Brzina upita | najbrža | brza | raste sa brojem kandidata (odeljak 3.2) |
| Upis | 91 ms po terminu; 1,4 s sa tri razreda | kao danas | kao danas |
| Posle ispravke solvera | ponovo izračunati sve | samo odrasli | samo odrasli |

### 3.1 Veličina indeksa

Red zauzima 261 B zajedno sa indeksima (mereno na 200.000 redova). Broj termina za 22 izvora **nije
izmeren**, jer živog skrepovanja nema. Zato tri pretpostavke, ponuda po izvoru × termina po ponudi:

| Pretpostavka | Termina | Danas, (b) i (c) | (a) bez dečjih cena | (a) sa tri razreda |
|---|---|---|---|---|
| mala, 50 × 5 | 5.500 | 8 MB | 0,13 GB | 1 GB |
| srednja, 200 × 10 | 44.000 | 67 MB | 1 GB | 7,8 GB |
| velika, 1.000 × 15 | 330.000 | 500 MB | 7,6 GB | 59 GB |

Broj od 683 reda je iz uzorka od 4 termina sa izmišljenim dečjim cenama (0 do 1, 2 do 11, stariji).

Kod (a) bi jedno punjenje u srednjem slučaju trajalo oko 1 h, a sa tri razreda oko 17 h na jednom
procesoru. Uz to, granice uzrasta se razlikuju po agenciji, pa bi razrede trebalo čuvati po terminu.
Puni uzrasti 0 do 17 daju 7.315 sastava dece, odnosno 409.640 kombinacija po terminu, što ne dolazi u obzir.

### 3.2 Brzina varijante (c)

Čitanje cena iz baze i solver za 2 odrasla i 2 dece (u proseku 0,1 ms po terminu):

| Kandidata | Čitanje | Solver | Zajedno |
|---|---|---|---|
| 1.000 | 26 ms | 100 ms | oko 0,13 s |
| 5.000 | 145 ms | 500 ms | oko 0,65 s |
| 20.000 | 463 ms | 2.000 ms | oko 2,5 s |

Solver je meren, pa pomnožen brojem termina; cela putanja još ne postoji.

* **Sažimanje uzrasta [TEH].** Deca koja za dati termin padaju u iste dečje cene računaju se kao isti
  uzrast. U 320 proba cena je uvek ostala ista, a ceo skup proba je bio 4 do 6 puta brži. Solver se ne
  menja, sažima se ulaz.
* **Velike grupe su sporije.** I sa sažimanjem, 4 odrasla i 4 dece traže oko 0,4 ms po terminu, a 8 odraslih i
  4 dece oko 1,5 ms, najviše 10 ms. U istoriji je zabeleženo oko 90 ms za teži skup soba.
* **Granica računanja [TEH].** Zbog toga sam broj kandidata nije dovoljna zaštita: 5.000 termina je 0,65 s za
  porodicu, a oko 8 s za najveću grupu. Predlog: najviše 5.000 kandidata **i** najviše 2 s rada solvera.
  Preko toga odgovor je 422 sa šifrom `search_too_broad`, a ne približna cena. Tekst je odluka 5.
* Svaka strana rezultata računa ponovo. Keš u API-ju, do 60 s kao danas, dodaje se tek ako merenje
  nad stvarnim podacima pokaže potrebu.

### 3.3 Zašto (b) otpada

* Pet termina (Ridos house, Vila Eleanna i Vila Zaharula) nema sobu za dvoje, pa za 2 odrasla nema cenu. Za
  2 odrasla i dete cenu imaju, npr. Ridos house 627 EUR. Varijanta (b) ih nikad ne bi pokazala.
* Za 1 odraslog i dete gubi svih 13 termina, jer jedan odrasli nema cenu ni u jednom.
* Redosled po ceni je pogrešan već u ovako malom uzorku (1 par od 78), a stranica se seče po njemu. Sa
  pravim dečjim cenama razlika raste, jer se popust za decu razlikuje po agenciji.

Indeks za ukupan broj osoba (dete kao odrasli) daje danas iste cene na svih 20 termina. Prestaje da
važi čim stignu dečje cene: sa izmišljenim, za 2 odrasla i dvoje dece, slaže se 17 od 20. Zato nije osnova.

## 4. Kako radi izabrana varijanta [TEH]

1. Isti filteri i ista vidljivost kao u v1. Umesto spoja sa indeksom čitaju se `price_option` redovi.
2. Solver za svaki termin, sa sastavom iz zahteva. Termin bez rešenja se broji u `unpricedOffers`.
3. Pravilo koje sklanja red bez prevoza kad ista agencija ima red sa prevozom traži da red sa prevozom
   **ima cenu**. Zato se primenjuje posle solvera, ne u SQL-u.
4. Poređenje je u RSD, po istom kursu kao indeks (odeljak 6). Pri istoj ceni redosled određuje `id` ponude.
5. Podaci stranice (smeštaj, agencija, doplate) čitaju se samo za prikazane redove.

**Prevoz druge agencije ide drugim putem.** Sedište je upisano kao soba za jednog, a solver ne dozvoljava
dete samo u sobi, ni dvoje u jednoj sobi. Provereno: sedište od 60 EUR za 2 odrasla i dete daje "nema
cene", kao i 2 odrasla uz `rooms=1`. Za `TRANSPORT` cena je zato zbir po osobi, bez broja soba. Time nestaje
i današnje ograničenje na šest mesta.

**Preduslovi, svaki je poseban zadatak, ovim redom:**

1. Jedno značenje kapacitetnih kolona (odluka vlasnika 4 iz `docs/PLAN.md`), uključujući pomoćne ležaje
   oktopoda. Dok značenje nije isto, dva izvora za isti hotel i istu porodicu mogu dati različite cene.
2. Poznata greška u solveru: deca se biraju po dečjoj ceni, a naplaćuju po ceni pomoćnog ležaja. Bez
   dečjih cena se ne vidi; mora da se ispravi pre nego što stignu.
3. Solver ne čita `slot = INFANT`, pa bi se cena za bebu tiho izgubila.
4. Adapteri čitaju dečje cene tamo gde ih agencija objavljuje. Ni u jednom od dva fixture-a nema
   pomena dece, pa treba proveriti objavljuju li ih ove agencije na drugoj stranici.

Pretraga sa decom može da izađe i pre koraka 4, ako korisnik vidi kako je cena računata (odeljak 5).

## 5. Kad cena nije tačna

| Slučaj | Predlog prikaza | |
|---|---|---|
| Sve dečje cene su iz cenovnika | cena, "Procena za 2 odraslih i 1 dete" | [VLASNIK] |
| Agencija nema dečju cenu (danas uvek) | cena, uz "Dete računato po ceni za odraslog; kod agencije može biti niža" | [VLASNIK] |
| Sastav ne staje u sobe, ili nije moguć traženi broj soba | ne prikazuje se kao red; broji se ispod zbira: "5 ponuda nema cenu za ovaj sastav" | kao v1 |
| Preširoka pretraga (odeljak 3.2) | nema rezultata, poruka da se suzi odredište ili datum | [VLASNIK] |

**[TEH]** U odgovoru cena dobija `childPricing`: `PRICE_LIST` (sve iz cenovnika) ili `AS_ADULT` (bar jedno dete po
ceni za odraslog). Za odrasle je `null`. Uz `adults` idu i `childAges` i `roomsUsed`.

Cena "kao za odraslog" je namerno viša procena: radije precenimo nego da obećamo manje (pravilo solvera 3).

**Sortiranje po ceni** meša tačne i visoko procenjene cene. Agencija bez dečje cene tako ispada skuplja nego
što jeste. To se ne može popraviti računanjem, samo oznakom uz red.

## 6. Kurs u indeksu [TEH]

Danas se ne vidi kojim kursom je `total_rsd` izračunat, a neizmenjene ponude zadržavaju stari kurs. Posle
promene kursa, dve ponude u evrima bi se zato poredile po različitom kursu i mogle da zamene mesta.

Nove kolone u `departure_price_index`:

| Kolona | Tip | Značenje |
|---|---|---|
| `fx_rate` | `NUMERIC(12, 6) NOT NULL` | RSD za jedinicu valute; 1 za RSD |
| `fx_date` | `DATE` | datum kursne liste; `NULL` za rezervni kurs i za RSD |
| `fx_source` | `TEXT NOT NULL` | `NBS`, `FALLBACK` ili `NONE` (RSD) |

Vreme preračuna već nosi `computed_at`.

**Pravilo: u indeksu je uvek jedan kurs po valuti.** Kad stigne nov, jedna transakcija menja sve redove te
valute: `total_rsd`, `per_person_rsd` i tri kolone. Solver se ne pokreće, jer je `total_amount` isti. Upis
ponude u međuvremenu uzima kurs koji je već u indeksu. Varijanta (c) čita isti kurs.

Korisniku se i dalje prikazuje samo valuta agencije. Preuzimanje kursne liste NBS je poseban zadatak.

## 7. C5: CHECK ograničenja nad cenama i terminima [TEH]

Nova migracija. Uslovi označeni sa ✓ provereni su nad redovima iz oba fixture-a i primera prevoza (21 termin,
52 cene, 122 reda indeksa), i nijedan red ih ne krši. Za postojeće baze: `NOT VALID`, pregled, pa `VALIDATE`.

**`departure`**
* `end_date >= start_date` ✓
* `nights BETWEEN 0 AND 60` ✓ (60 je granica iz `DepartureIn`; 0 je jednodnevni izlet)
* `min_price > 0` i `min_price_rsd > 0`, ili `NULL` (prvo ✓)
* `seats_left >= 0`, ili `NULL`
* `currency ~ '^[A-Z]{3}$'` ✓
* `transport_type` i `board_type` iz enuma (`board_type` sme `NULL`)

**`price_option`**
* `amount > 0`, osim za `CHILD` i `INFANT`, gde je dozvoljena nula (besplatno dete) ✓
* `amount_rsd > 0` i `original_amount > 0`, ili `NULL`
* `capacity_adults >= 1`, `capacity_extra >= 0` ✓
* `capacity_total = capacity_adults + capacity_extra` ✓ (samo ako odluka o kolonama ne promeni značenje)
* `child_age_from` i `child_age_to` između 0 i 17, `from <= to`, i samo uz `CHILD` ili `INFANT`
* `slot = 'UNIT'` ako i samo ako je `pricing_basis` po jedinici (`PER_UNIT_...`)
* `min_stay_nights >= 1`, ili `NULL`
* `currency ~ '^[A-Z]{3}$'`; `slot`, `pricing_basis` i `board_type` iz enuma

**`departure_price_index`**
* `pax BETWEEN 1 AND 8`, `rooms_used BETWEEN 1 AND 6` ✓
* `total_amount > 0` ✓, `total_rsd > 0`, `per_person_rsd > 0`, `fx_rate > 0`
* `fx_source` iz enuma; `(fx_source = 'NBS') = (fx_date IS NOT NULL)`; uz `NONE` valuta je RSD i `fx_rate = 1`

**`surcharge` i `exchange_rate`**
* `surcharge.amount >= 0`, ili `NULL`; iznos ne sme bez valute; `kind`, `unit`, `payable`, `code` iz enuma
* `exchange_rate.rate_rsd > 0`

**Namerno nije na spisku:**
* `original_amount >= amount`. Kod soleazura je puna cena ponekad niža od akcijske (1 od 14 u fixture-u).
* `nights = end_date - start_date`. Danas važi za sve, ali noćni autobus sme da ima noć manje.

Ostale enum kolone (agencija, izvor, smeštaj, runde) nisu cene ni termini i idu u posebnu migraciju.

## 8. Forma i parametri

| Polje | Vrednosti | Podrazumevano | U adresi |
|---|---|---|---|
| Odrasli | 1 do 8 | 2 | `adults=2` |
| Deca | 0 do 4 | 0 | nema, broji se iz uzrasta |
| Uzrast, po jedno polje za svako dete | 0 do 17 ("manje od 1" je 0) | prazno, obavezno | `childAges=5&childAges=9` |
| Broj soba | "Nije bitno", 1 do 6 | "Nije bitno" | `rooms=2`, ili bez parametra |

* **[TEH]** Uzrast nema podrazumevanu vrednost: forma se ne šalje dok nije izabran za svako dete. API vraća 422
  za uzrast van opsega, više od 4 dece i `rooms` veće od broja odraslih, jer svaka soba traži odraslog.
* **[TEH]** `rooms` znači **tačno** toliko soba. Za 4 odrasla i dve sobe cenu ima 13 od 20 termina, a bez
  zadatog broja 18.
* **[TEH]** Uzrast se ne upisuje u bazu i ne vezuje za osobu. Nalazi se u adresi stranice, pa i u logu
  servera; to treba navesti u politici privatnosti.
* **[VLASNIK]** Raspored dece po sobama se ne pita. Solver bira najjeftiniji, a red pokazuje koje su sobe.

## 9. Odluke vlasnika

| # | Pitanje | Predlog |
|---|---|---|
| 1 | Prikazati ponudu kad agencija nema dečju cenu, uz napomenu, ili je sakriti? | prikazati; inače bi danas svaka pretraga sa decom bila prazna |
| 2 | Tekst te napomene | "Dete računato po ceni za odraslog; kod agencije može biti niža" |
| 3 | Cena "po osobi" kad ima dece | ne prikazivati, samo ukupno: deljenje sa decom daje broj koji niko ne plaća |
| 4 | Uzrast deteta važi na dan polaska ili povratka? | na dan polaska, uz natpis "uzrast na dan polaska"; agencije to rade različito |
| 5 | Kad je pretraga preširoka | poruka "Izaberite odredište ili datum", bez približnih cena |

Odluka o značenju kapacitetnih kolona (broj 4 u `docs/PLAN.md`) i dalje je otvorena i prethodi svemu ovome.

## 10. Testovi

1. 2 odrasla i dete: cena u odgovoru jednaka solveru za svaki termin oba fixture-a, preko `str()`.
2. Vila Eleanna (1497 EUR) i Ridos house od 07.09. (627 EUR) izlaze za 2 odrasla i dete, iako za 2 odrasla
   nemaju cenu.
3. Redosled po ceni je tačan i preko granice stranice, sa dečjim cenama koje menjaju poredak.
4. Bez dece i soba odgovor je isti kao u v1.
5. Sažimanje uzrasta ne menja cenu, za sve sastave i termine iz testova.
6. `childPricing` je `AS_ADULT` kad bar jedno dete nema svoju cenu.
7. Prevoz druge agencije: 2 odrasla i dete je tri sedišta; `rooms` na njega ne utiče.
8. Red bez prevoza se ne sklanja ako red sa prevozom nema cenu za taj sastav.
9. Preko granice računanja: 422, nikad delimičan rezultat.
10. Nov kurs menja sve redove jedne valute odjednom; redosled unutar valute ostaje isti.
11. Svaki CHECK ima test koji upisuje neispravan red i očekuje odbijanje.

## 11. Šta ovde nije pokriveno

* Cena za "drugo dete" različita od prvog, i popusti po broju noći: nijedan izvor je još ne daje.
* Usluga upisana na pojedinačnoj ceni (`price_option.board_type`): solver je ne gleda, kao ni u v1.
* Broj slobodnih soba se ne zna, pa je svaka cena i dalje procena.
