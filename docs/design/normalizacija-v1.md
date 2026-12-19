# Normalizacija preko agencija

Status: predlog, čeka pregled. Nema koda. Dopunjuje stavku B1 iz `funkcije-v1.md`.

**Cilj:** isti hotel, soba, usluga, prevoz i mesto prepoznaju se kao isti i kad ih agencije pišu različito, da bi poređenje imalo smisla.
**Pravilo koje je iznad svega:** pogrešno spojen hotel je gori od duplikata. Kad nismo sigurni, ne spajamo.
**[VLASNIK]** označava otvorenu odluku; sve su u odeljku 9.

## 1. Kratko

* **Usluga, prevoz i soba** su mali, zatvoreni spiskovi. Rešavaju se rečnikom u kodu, sa testovima.
* **Mesta i hoteli** su otvoreni spiskovi. Rešavaju se tabelama drugih imena u bazi, a nejasno ide u red za potvrdu (`PENDING`).
* **Sličnost imena ne sme sama da spaja hotele.** Merenje pokazuje da različiti hoteli mogu da liče više nego dva zapisa istog.
  Sličnost služi samo da predloži kandidata.
* **Današnji kod ponekad spaja pogrešno** (odeljak 3). To mora da se ispravi pre nego što drugi izvor donese iste hotele.
* Model sme samo da predlaže. Nijedan njegov predlog se ne primenjuje bez potvrde.

## 2. Šta postoji

| Oblast | Danas | Gde |
|---|---|---|
| Tekst | ćirilica u latinicu, bez kvačica, mala slova, bez znakova | `normalize/text.py`, u bazi `norm_text()` |
| Usluga | pravila za oko 40 zapisa, šest usluga | `normalize/board.py` |
| Soba | `1/2+1`, `A2/4`, "dvokrevetna", "za 4 osobe" u broj ležaja | `normalize/rooms.py` |
| Prevoz | pravila za šest vrsta | `normalize/transport.py` |
| Zvezdice | odvaja `3*`, `4*+`, "3 zvezdice", samo na kraju imena | `strip_stars()` |
| Mesta | tabela drugih imena, tačno ime, pa sličnost od 0,82; ostalo `PENDING` | `geo/resolver.py` |
| Hoteli | ime bez "hotel", "vila" i sličnog, isto mesto, pa sličnost od 0,90 | `accommodation/resolver.py`, ADR 0003 |

Oba današnja adaptera koriste samo deo toga: nijedan ne poziva pravila za uslugu ni za prevoz. Ona su testirana, ali još nisu
proverena na pravim stranicama agencija.

## 3. Šta danas ne radi

Provereno 19.12.2026. na test bazi, kroz postojeći kod. Upisi su poništeni.

### 3.1 Spajanje hotela

| Par u istom mestu | Danas | Treba |
|---|---|---|
| "Vila Marija" (2*) i "Hotel Marija" (5*) | **spojeno** | odvojeno |
| "Vila Sunce" i "Vila Sunce", oba sa nepoznatim mestom | **spojeno** | odvojeno |
| "Hotel Porto Matina" i "Porto Matina 3*" | spojeno | spojeno |
| "Vila Penny" i "Vila Penny - Hanioti" | odvojeno | spojeno ili predlog |
| "Hotel Alexandra Beach" i "Hotel Aleksandra Beach" | odvojeno | predlog |

* **N1. Vrsta objekta se baca, a zvezdice se ne proveravaju** kad se imena poklope posle skraćivanja. Zvezdice se gledaju samo kod
  sličnosti, a ta grana skoro nikad ne radi. Posledica je cena jednog objekta pod imenom drugog.
* **N2. Dva nepoznata mesta se tretiraju kao isto mesto.** ADR 0003 je to svesno dozvolio, ali "nepoznato" ne znači "isto". Izmena
  traži dopunu tog ADR-a.

Danas nema štete, jer dva uključena izvora u sačuvanim stranicama nemaju nijedan zajednički smeštaj.

### 3.2 Zašto sličnost nije dovoljna

| Par | Sličnost | Isto? |
|---|---|---|
| sun beach / sun beach 2 | 0,83 | ne |
| marija / marija 2 | 0,78 | ne |
| porto matina / porto matina beach | 0,68 | ne zna se |
| blue sea / blue sea beach | 0,64 | ne zna se |
| porto matina / porto marina | 0,62 | ne |
| aleksandra / alexandra | 0,50 | da |
| nikolas / nicolas | 0,45 | da |

Ne postoji prag koji razdvaja ova dva slučaja. Nizak prag spaja različite hotele, a visok ne hvata iste.
Prag od 0,90 danas praktično ne opali ni zbog drugog razloga: poredi skraćeno ime sa punim (`docs/ISTORIJA.md`, odeljak 6).

### 3.3 Mesta

| Zapis | Danas |
|---|---|
| "Sithonia", "Pefkochori", "Ханиоти" | prepoznato |
| "Chanioti", "Nea Marmaras" | `PENDING` |
| "Hanioti - Halkidiki", "Hanioti, Kasandra", "Letovanje Hanioti 2027" | `PENDING` |

* **N3.** Ponuda sa neprepoznatim mestom **ne izlazi u pretrazi po mestu**. Korisnik je ne vidi, a uzbune nema.
* **N4.** Potvrda mesta danas ne bi popravila već upisane ponude. Ponuda čiji se sadržaj nije promenio preskače upis, pa ostaje bez mesta.
* Mesta su ipak bezbednija od hotela: najsličnija dva različita u našem spisku od 325 su Lukovska Banja i Banja Luka, sa 0,63. To je daleko od praga 0,82.

### 3.4 Usluga, soba, prevoz

| Zapis | Danas | Treba |
|---|---|---|
| "doručak i večera" | noćenje s doručkom | polupansion |
| "Soba na plaži" | najam, zbog reči "na" | nije navedeno |
| "HB / AI" | samo all inclusive | dve usluge, svaka sa svojom cenom |
| "All inclusive light" | all inclusive | all inclusive, uz prikaz tačnog teksta |
| "DBL", "SGL", "TRPL" | 2 osobe, nesigurno | 2, 1, 3 |
| "APP 4" | 2 osobe, nesigurno | apartman za 4 |
| "apartman za 2-3 osobe" | 3 osnovna ležaja | 2 osnovna i 1 pomoćni |
| "van sezone" | minibus, zbog reči "van" | nije navedeno |
| "samostalan dolazak", "individualno" | nije navedeno | sopstveni prevoz |
| "автобус" | nije navedeno | autobus |

Pogrešna usluga pravi pogrešno poređenje, jer polupansion prikazan kao noćenje s doručkom izgleda preskupo.

**N5. Ćirilica nije ista u Pythonu i u bazi.** Python od "Халкидики" pravi `halkidiki`, a `norm_text()` prazan tekst. Pravilo 5 u
`apps/api/CLAUDE.md` traži isti rezultat, a postojeći test ne pokriva ćirilicu.

## 4. Kako se šta svodi na isto

### 4.1 Usluga i prevoz

* Rečnik ostaje u `travelcore`, kao čista funkcija. Svaki novi zapis je jedan red i jedan test.
* Kratke i česte reči ("na", "so", "ro", "van", "let") važe samo kad su **cela ćelija** ili stoje u polju za uslugu, nikad u rečenici.
* Nepoznat zapis je `NONE` i ide u spisak nepoznatih reči, sa brojem ponuda. Nikad se ne pogađa.
* Čuva se i tačan tekst agencije. "All inclusive light" i "Ultra all inclusive plus" inače izgubljeni postaju isto.
* "Autobusom ili sopstvenim prevozom" su dve mogućnosti, a ne jedna; to već postoji (`parse_transport_options`).

### 4.2 Soba

**Ne porede se nazivi soba, nego cena za isti sastav putnika.** Solver već računa najpovoljniji raspored, pa su `1/2` i "dvokrevetna" isto čim
daju isti broj ležaja.

| Podatak | Svodi se na |
|---|---|
| Vrsta | soba, studio, apartman, cela kuća |
| Ležajevi | osnovni i pomoćni |
| Cena | po osobi ili za celu jedinicu |
| Ostalo ("pogled na more", "renovirano") | tekst agencije; prikazuje se, ne poredi se |

* `1/3+1` nema isto značenje kod svih: kod Oktopoda je dodatni ležaj već u ceni, a inače se plaća posebno. Značenje se zato određuje **u adapteru**, ne
  rečnikom. Zavisi od odluke 4 u `docs/PLAN.md`.
* Oznaka sobe je jedinstvena samo unutar jedne ponude. Jedan adapter u nju upisuje i tip ("1/2-std"), drugi ne, pa se između agencija ne poredi.
* Kad je prepoznavanje nesigurno, soba se ne upisuje kao dvokrevetna, nego ide u upozorenje.

### 4.3 Mesto

1. Tekst se deli po znakovima `,`, `-`, `/`, `(`. Izbacuju se reči koje nisu mesto: "letovanje", "zimovanje", "apartmani", godina.
2. Svaki deo se traži u tabeli drugih imena i među našim mestima.
3. Ako su delovi nadređeni jedan drugom (Hanioti, pa Halkidiki), uzima se **najuže**. Ako se protive, ide u `PENDING`.
4. Za grčka imena dodaje se poređenje po izgovoru: `ch` i `h`, `th` i `t`, `ph` i `f`, `c` i `k`, `y` i `i`, duplo slovo. Tako "Chanioti" nalazi Hanioti.
   Pogodak je predlog, ne potvrda.
5. Sličnost od 0,82 ostaje, jer za mesta nije dala pogrešan par. Ocena se upisuje u `confidence`, koje danas uvek ostaje 1.

### 4.4 Hotel

Ime se skraćuje kao i danas, ali se **vrsta objekta i zvezdice čuvaju kao podatak**, ne bacaju. Zvezdice se čitaju i sa početka i iz sredine imena.
Ime mesta na kraju ("Vila Penny - Hanioti") skida se samo kad je to isto mesto u kom je i ponuda.

| Slučaj, uvek u istom poznatom mestu | Ishod |
|---|---|
| Isti izvor i isti broj hotela na njegovom sajtu | isto |
| Potvrđeno drugo ime | isto |
| Isto skraćeno ime, vrsta i zvezdice se ne protive, ime ima bar dve reči | isto, automatski |
| Isto skraćeno ime od jedne reči ("Marija", "Elena") | predlog |
| Isto ime, a različita vrsta ili više od pola zvezdice razlike | predlog, sa upozorenjem |
| Slično ime ili isti izgovor | predlog |
| Različit broj u imenu ("Sun Beach" i "Sun Beach 2") | nije isto, i ne predlaže se |
| Mesto nepoznato | nikad se ne spaja |

Podatak koji jedna strana nema ne potvrđuje ništa. "Porto Matina" i "Hotel Porto Matina" se spajaju jer se ne protive i ime je dovoljno određeno.
Kad u mestu postoje **dva** kandidata sa istim skraćenim imenom, ništa se ne spaja automatski.

Dodatni dokazi, kad ih ima: adresa, koordinate, isti link hotela. Slike se ne koriste (V7).

## 5. Red za potvrdu

Današnje tabele pamte ime i status, ali ne i **sa čim** je predloženo spajanje. Predlog je nova tabela:

| Polje | Čemu služi |
|---|---|
| vrsta | mesto ili hotel |
| izvor, tačan tekst, skraćen tekst, mesto | šta je stiglo |
| kandidat i ocena | sa čim možda treba spojiti |
| dokazi | ime, vrsta, zvezdice, adresa, šta se protivi |
| predložio | pravilo, sličnost ili model |
| status, ko je odlučio i kada | `PENDING`, `CONFIRMED`, `REJECTED` |

* **Odbijen par se pamti** i više se ne predlaže.
* **Potvrda odmah popravlja ponude** koje čekaju, u istoj transakciji (rešava N4).
* **Spajanje može da se poništi.** Oba zapisa hotela ostaju, a jedan pokazuje na drugi. Poništavanje vraća ponude tamo gde su bile.
* **Redosled:** prvo mesta, jer bez njih ponuda nije vidljiva. Zatim hoteli, po broju ponuda koje zavise od odluke.
* Dok hotel čeka, ponuda se normalno prikazuje kao poseban hotel. Najgore što korisnik vidi je duplikat.

**[VLASNIK]** ko potvrđuje i kroz šta:

| Način | Za | Protiv |
|---|---|---|
| **Komanda u terminalu (predlog za početak)** | najbrže za izradu, bez novog ekrana i prijave | samo na računaru sa pristupom bazi |
| Tabela koja se popuni i učita | više odluka odjednom | lako se pomeri red; traži proveru pri učitavanju |
| Admin strana | najudobnije, dva hotela jedan pored drugog | traži prijavu i izgled; ima smisla tek sa stotinama parova |

## 6. Uvođenje nove agencije

Cilj je da čovek gleda samo ono što pravila nisu rešila.

1. Adapter se pusti bez upisa, nad sačuvanim stranicama.
2. Skupe se **različiti** zapisi mesta, hotela, usluga, soba i prevoza, sa brojem ponuda uz svaki.
3. Rečnik i tabele prepoznaju šta mogu.
4. Za ostatak se prave predlozi po izgovoru i sličnosti (`pg_trgm`), najviše tri po zapisu.
5. Samo za ono što je i dalje bez predloga može se pitati model (odeljak 7).
6. Čovek potvrđuje, počevši od zapisa sa najviše ponuda.
7. Zapis koji važi za sve agencije ide u opšti rečnik, a poseban običaj jedne agencije samo uz taj izvor. Tabele to već podržavaju (`source_id`).

**Izvor se uključuje** kad je mesto poznato za bar 95% ponuda, a nijedna soba sa cenom nema nesiguran broj ležaja. Prag od 95% je pretpostavka i
podešava se posle prve nove agencije.

Svaka sledeća agencija traži manje rada, jer koristi već potvrđena imena. Koliko manje, ne zna se dok se ne izmeri.

## 7. Uloga modela

* Dobija: jedan zapis, mesto, i do deset kandidata iz naše baze.
* Vraća: broj jednog kandidata ili "nijedan", i kratko obrazloženje. Svaki drugi odgovor se odbacuje.
* Predlog ide u red kao `PENDING`, sa oznakom da je od modela. **Nikad se ne potvrđuje sam, bez obzira na sigurnost.**
* Ne predlaže nova mesta, zvezdice, usluge ni broj ležaja.
* Pita se jednom po novom zapisu, ne u svakom krugu. Odgovor se pamti.

Ime sa tuđeg sajta je neprijateljski ulaz: može da sadrži uputstvo za model. Zato se skraćuje na 100 znakova, a model bira samo između ponuđenih
brojeva. Pravilo 7 u `apps/scrapers/CLAUDE.md` danas zabranjuje slanje skrepovanog sadržaja modelu. **[VLASNIK]** potreban je izričit
izuzetak; bez njega korak 5 iz odeljka 6 otpada, a sve ostalo radi isto.

## 8. Šta se meri

| Mera | Zašto |
|---|---|
| Udeo ponuda bez mesta, po izvoru | to su ponude koje korisnik ne vidi |
| Broj nepoznatih zapisa usluge, sobe i prevoza | pokazuje šta fali u rečniku |
| Veličina reda i starost najstarijeg predloga | da li čovek stiže |
| Udeo odbijenih predloga, po načinu predlaganja | da li pravila i model vrede |
| Poništena spajanja | svako je mogući pogrešan hotel; cilj je nula |

Pre svake izmene pravila pušta se **spisak proverenih parova** (isto i nije isto), koji počinje tabelama iz odeljka 3. Nijedan par "nije isto" ne sme da
bude spojen. Propušten isti par je dozvoljen.

## 9. Odluke vlasnika

| # | Pitanje | Predlog | Pre |
|---|---|---|---|
| 1 | [VLASNIK] Prag za automatsko spajanje hotela | bez praga sličnosti: spaja se samo po pravilima iz 4.4, a sličnost samo predlaže | koraka 3 |
| 2 | [VLASNIK] Prag za mesta | ostaje 0,82 | koraka 4 |
| 3 | [VLASNIK] Ko potvrđuje `PENDING` | vlasnik | koraka 3 |
| 4 | [VLASNIK] Kroz šta | komanda u terminalu, kasnije admin strana | koraka 3 |
| 5 | [VLASNIK] Sme li model da dobije imena sa sajtova | da, uz ograničenja iz odeljka 7 | koraka 6 |
| 6 | [VLASNIK] Prikaz različitih vrsta all inclusive usluge | isti filter, uz tačan tekst agencije u redu | koraka 2 |

## 10. Redosled izrade

| Korak | Sadržaj | Zavisi od |
|---|---|---|
| 1 | N1 i N2: zaustaviti pogrešno spajanje, dopuna ADR 0003 | ništa; pre drugog izvora sa istim hotelima |
| 2 | Rečnik usluge, sobe i prevoza (3.4), spisak nepoznatih reči, tačan tekst usluge | odluka 6 samo za prikaz |
| 3 | Red za potvrdu, komanda, poništavanje (N4) | 1, odluke 1, 3 i 4 |
| 4 | Mesta: deljenje teksta, nadređena mesta, izgovor (N3) | 3, odluka 2 |
| 5 | N5: ćirilica u `norm_text()`, nova migracija uz ponovnu izgradnju indeksa | ništa |
| 6 | Izveštaj za novu agenciju, pa model kao predlog | 3, odluka 5 |

Stavka B1 u `funkcije-v1.md` procenjena je na 4 zadatka. Pokriva korake 1 i 3, pa ostali koraci dolaze povrh te procene.
