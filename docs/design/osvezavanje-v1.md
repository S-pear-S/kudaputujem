# Dnevno osvežavanje ponuda

Status: delom napravljeno (zadaci 042, 079, 082 i 083). Nastavak `docs/PLAN.md` (M5) i `docs/STRATEGIJA-IZVORA.md`.

**Cilj:** sajt se svaki dan sam osveži novim cenama, terminima i ponudama.
**Odlučeno** ([0006](../decisions/0006-odluke-prikaz-i-osvezavanje.md)): jednom dnevno za sve izvore, uzbune mejlom, model sme da vidi sačuvan HTML pri popravci uz ograde iz 5.2. Kasnije se učestalost
po izvoru računa iz izmerene stope promene (odeljak 3.5).

**Preduslovi:** domen i kontakt mejl za User-Agent (odluka 2 u `docs/PLAN.md`), i ispravke iz odeljka 2. Do tada se nijedan
pravi sajt ne obilazi.

## 1. Kratko

* Jedan tajmer na serveru na svakih 10 minuta pita bazu koji izvori su na redu. Raspored stoji u bazi, ne u tajmeru.
* Izvori se obilaze uporedo, a svaki domen najviše jednom u 2 sekunde. Zato krug traje koliko najveći izvor, a ne koliko
  svi zajedno, dok ima dovoljno radnika.
* Najveći poznat izvor (Oktopod) traje oko 37 minuta. Za 22 izvora dovoljna su 2 radnika, za 300 oko 15, uz pretpostavku od
  350 stranica po izvoru.
* Nijedan model ne učestvuje u redovnom krugu. Model samo predlaže popravku adaptera, a čovek je odobrava.

## 2. Šta mora da se ispravi pre prvog automatskog kruga

| # | Nalaz | Posledica | Ispravka |
|---|---|---|---|
| P1 | SUSPECT provera broji samo nove i izmenjene ponude, ne i nepromenjene (`apps/api/src/travelapi/crawl/service.py`) | zdrav izvor kome se ništa nije promenilo dobija SUSPECT, i **nestale ponude se nikad ne gase** | brojati sve viđene ponude; nova kolona za nepromenjene u `crawl_run` |
| P2 | Jedna stranica sa greškom 500 obara ceo krug (`apps/scrapers/src/travelscrape/core/pipeline.py`) | izvor sa 1.093 stranice retko bi završio krug | greška se beleži po stranici, krug ide dalje |
| P3 | Gašenje gleda samo da li je ponuda viđena | posle P2 bi ponuda sa stranice koja je pala bila ugašena, a i dalje postoji | gasi se samo ako je stranica uspešno pročitana bez nje, vraća 404 ili 410, ili je nema u mapi sajta |
| P4 | SUSPECT sprečava gašenje, ali ne i upis | pokvaren adapter odmah upisuje **pogrešne cene**, jer se šalje u delovima tokom kruga | ceo krug se prvo proveri, pa tek onda upiše (odeljak 4) |
| P5 | `crawl_delay_ms` i `schedule_cron` postoje u bazi, a skreper ih ne čita | podešavanje po izvoru nema nikakvog dejstva | raspored i razmak čitati iz baze |
| P6 | Razmak od 2 s važi unutar jednog procesa | dva procesa za isti domen udvostručuju brzinu | zaključavanje po domenu u bazi |
| P7 | Broj stranica se ne šalje u izveštaju kruga | trajanje i pokrivenost ne mogu da se prate | slati broj uspelih i palih stranica |
| P8 | `raw_document` postoji, ali ga niko ne puni | nema nad čim da se popravi adapter | čuvati HTML (odeljak 4, rok je odluka 5 u `docs/PLAN.md`) |
| P9 | `expected_min_items` je 20 za oba izvora, upisano unapred | mali izvor može stalno da bude SUSPECT: sačuvani isečak Sole Azura daje 7 ponuda | postaviti po prvom potvrđenom pravom krugu |

**Urađeno u zadatku 042:** P1, P2, P3, P4 i P7. Ostalo: P5, P6, P8 i P9.

**Urađeno u zadatku 079:**

* **Krug koji preživi pad.** Novi krug zatvara onaj koji je pad ostavio otvoren: postaje FAILED, nijedna ponuda se ne gasi, i obilazak
  kreće od početka. Zatvoren krug više ne prima ponude (409 `run_closed`).
* **Jedan proces po izvoru** (`core/run_lock.py`). Bravu pušta sam operativni sistem kad proces padne. Važi na jednom računaru; za više
  radnika i dalje treba P6.
* **Ključ po seriji** (`batch_key`). Skreper seriju bez odgovora šalje ponovo, najviše 4 puta, a API je po ključu broji jednom.
* **Stanje izvora i uzbuna**, odeljak 5.1.

**P1 je proveren na test bazi, pre ispravke** (19.12.2026, 200 izmišljenih ponuda, svaka sa 12 termina i 36 cena, uklonjene posle merenja):

| Krug | Novo | Izmenjeno | Isto | Ishod | Ugašeno | Po ponudi |
|---|---|---|---|---|---|---|
| Dan 1 | 200 | 0 | 0 | OK | 0 | 110 ms |
| Dan 2, sve isto | 0 | 0 | 200 | **SUSPECT** | 0 | 5 ms |
| Dan 3, 5 izmenjenih, 10 nestalo | 0 | 5 | 185 | **SUSPECT** | **0, a treba 10** | 7 ms |

Nepromenjena ponuda je oko 20 puta jeftinija, pa `content_hash` zaista štedi upis.

## 3. Raspored

### 3.1 Ko pokreće krug

| Način | Za | Protiv |
|---|---|---|
| cron, po jedan red za svaki izvor | najjednostavnije | raspored van baze; propušten termin se ne nadoknađuje |
| **systemd timer i tabela u bazi (predlog)** | jedan tajmer za sve izvore, nadoknađuje propušteno posle restarta, podržava učestalost po izvoru | traži mali program koji bira izvore |
| Poseban servis (Prefect, Temporal i slično) | gotov pregled i ponavljanje | nov servis za održavanje, traži ADR; za ovaj obim prerano |

Ako hosting nema systemd, isti program može da pokreće cron ili zakazani posao hostinga. Zavisi samo od baze.

**Urađeno u zadatku 082:** jedna komanda dnevno, `travelscrape daily`, i primeri za systemd i cron
([RASPORED](../RASPORED.md)). Izvori idu jedan za drugim, pa tabela sa terminima još nije potrebna. Sledeći predlog važi za više izvora.

**Predlog:** na svakih 10 minuta program uzme izvore čiji je termin prošao (`next_run_at`), zaključa domen i obiđe ga. Na kraju upiše
sledeći termin. Ako se prethodni krug istog izvora nije završio, novi se ne pokreće. Krug koji dugo stoji u `RUNNING` zatvara se kao
FAILED. Konačan oblik trajnog izvršavanja je odluka 6 u `docs/PLAN.md`.

### 3.2 Kada i kojim redom

* **Prozor:** 01 do 06 h po beogradskom vremenu. Tada sajtovi agencija imaju najmanje posetilaca, a ujutru su cene nove.
* **Redosled:** prvo izvori sa najdužim krugom, da se završe u prozoru. Zatim oni koji su najduže bez uspešnog kruga.
* **Rasipanje:** svaki izvor ima svoj stalan minut, izveden iz imena, uz pomeraj do 15 minuta. Tako svi ne kreću u isto vreme.
* **Zajednički server:** Oktopod je na platformi `cloudhosting.rs` koju koristi više agencija. Kad više izvora deli server, razmak važi za
  server, ne za domen.
* **Ponavljanje posle kvara:** mrežna greška ili 5xx ponavlja se posle 1 sata, pa posle 4 sata, i tu se staje. Posle 403, 429 ili zabrane u
  `robots.txt` nema ponavljanja tog dana.

### 3.3 Trajanje

Računica: `broj stranica x 2 s`. To je donja granica. Veći `Crawl-delay`, spor odgovor i ponavljanja produžavaju krug.

| Izvor | Stranica | Najkraće | Osnov |
|---|---|---|---|
| Sole Azur | 1 | nekoliko sekundi | adapter čita jednu stranicu |
| Oktopod | 1.093 i mapa sajta | 36,5 min | mapa sajta, potvrđeno u adapteru |
| 1A Travel | 728 odredišta, bez ponuda | nepoznato | cena samo kroz pretragu, više upita po ponudi |
| Ostalih 19 | nepoznato | nepoznato | recon nije utvrdio broj stranica |

22 izvora su 30 agencija iz `docs/SOURCES.md`, bez 7 trajno isključenih i bez Kon Tikija, čiji `robots.txt` takođe zabranjuje.

Pošto je broj poznat samo za dva izvora, ostatak je prikazan kroz tri pretpostavke. Srednja (350) je blizu broja adresa u mapama sajta
Big Blue-a i Fibule (oko 350 i 366). Ti sajtovi su isključeni i služe samo kao mera veličine.

| Stranica po nepoznatom izvoru | 22 izvora | 100 izvora | 300 izvora |
|---|---|---|---|
| **Zahteva dnevno:** 100 | 3.096 | 10.896 | 30.896 |
| 350 | 8.096 | 35.396 | 105.396 |
| 1.000 | 21.096 | 99.096 | 299.096 |
| **Jedan za drugim:** 100 | 1,7 h | 6,1 h | 17,2 h |
| 350 | 4,5 h | 19,7 h | 58,6 h |
| 1.000 | 11,7 h | 55,1 h | 166,2 h |
| **Radnika za 4 sata:** 100 | 1 | 2 | 5 |
| 350 | 2 | 5 | 15 |
| 1.000 | 3 | 14 | 42 |
| **Radnika za 20 sati:** 100 | 1 | 1 | 1 |
| 350 | 1 | 1 | 3 |
| 1.000 | 1 | 3 | 9 |

"Radnik" je jedan domen koji se obilazi u datom trenutku, ne jedan server. Više radnika može da stane u isti proces.
Broj radnika je najmanji mogući; u praksi treba oko trećine više, jer izvori nisu iste veličine.

**Jedan domen ne može brže.** Za 4 sata staje najviše 7.200 stranica sa jednog sajta. Veći izvor mora da se podeli na više dana
ili da se obilaze samo stranice koje se menjaju.

### 3.4 Šta se menja sa brojem izvora

| | 22 | 100 | 300 |
|---|---|---|---|
| Uporedni domeni | 2 do 3 | 5 do 14 | 15 do 42, ili raspodela kroz dan |
| Raspored | noćni prozor | noćni prozor, najveći počinju ranije | ceo dan: mali izvori danju, veliki noću |
| Red poslova | tabela u bazi | ista tabela, više radnika | ista tabela, radnici po potrebi na više servera |
| Upis u bazu | zanemarljiv | zanemarljiv | oko 8 min kad je sve isto, oko 3 h kad je sve novo (jedan upis u isto vreme) |
| Adapteri | po izvoru | **po platformi**, inače održavanje postaje najveći trošak | isto |
| Uzbune | po izvoru | dnevni zbir i samo hitno odmah | isto, uz grupisanje po platformi |

Upis je računat iz merenja u odeljku 2, uz jednu ponudu po stranici i 350 stranica po izvoru. Meren je na razvojnom računaru,
pa na serveru može biti drugačiji.

### 3.5 Učestalost prema izmerenoj promeni

Posle najmanje 14 dnevnih krugova po izvoru zna se koliko se sajt stvarno menja.

**Šta se meri i gde se čuva:**

| Podatak | Mesto |
|---|---|
| Broj provera i broj promena po stranici, vreme poslednje promene | nova tabela `page_state`, jedan red po adresi |
| Otisak sadržaja stranice | `page_state`, računat iz **pročitanih ponuda**, ne iz sirovog HTML-a |
| Promena po ponudi | `content_hash` i `last_changed_at`, već postoje |
| Novo, izmenjeno, isto, nestalo po krugu | `crawl_run` (posle P1) |

Sirov HTML se često menja i kad cena ostane ista (brojači, datumi, tokeni), pa bi dao lažno visoku stopu. Krug u kome je promenjen
adapter ne ulazi u račun: tada se menja naše čitanje, a ne sajt.

**Računica,** za `n` provera u jednakom razmaku i `X` uočenih promena:

```
stopa    = -ln((n - X + 0,5) / (n + 0,5))     promena po danu, kad je razmak jedan dan
razmak   = -ln(1 - p) / stopa                 dana između dva kruga
```

`p` je prihvatljiva verovatnoća da je cena promenjena, a mi to još ne znamo. Običan količnik `X / n` potcenjuje stopu, jer više promena između
dve provere vidi kao jednu.

| Promena u 14 dana | Stopa | Razmak uz p = 20% | Primenjeno |
|---|---|---|---|
| 2 | 0,15 dnevno | 1,5 dan | jednom dnevno |
| 5 | 0,42 dnevno | 0,5 dana | dva puta dnevno |
| 12 | 1,76 dnevno | 3 sata | na 6 sati, zbog donje granice |

Za izvor se uzima medijana stranica koje su se menjale. Stranica koja se nikad nije promenila ne određuje učestalost, ali se i dalje obilazi.

**Granice:**
* Najčešće na 6 sati, i nikad tako da obilazak traje duže od četvrtine razmaka.
* Najređe na 2 dana. Pretraga krije ponudu koja nije viđena 96 sati, pa i posle jednog neuspelog kruga mora da ostane vremena za sledeći.
* Promena najviše za jedan korak nedeljno, da jedan neobičan dan ne promeni raspored.
* Ista stranica je skupa koliko i promenjena: razmak od 2 s važi za obe. Zato je kasnija ušteda da se često obilaze samo stranice koje se menjaju.

`Last minute` izvori nemaju poseban raspored; i za njih odlučuje merenje.

## 4. Tok jednog kruga

1. **Dozvole.** Izvor je uključen, ima verdikt uslova i `robots.txt` sa datumom (baza to već traži). `robots.txt` se čita ponovo u svakom krugu.
2. **Otkrivanje.** Mapa sajta, pa adrese ponuda iz nje. Ako je mapa prazna ili upola manja nego juče, krug staje pre preuzimanja.
3. **Preuzimanje.** Kroz postojeći `HttpFetcher`: razmak, najviše 2 uporedna zahteva, zaštita od unutrašnjih adresa. Ako sajt šalje `ETag`
   ili `Last-Modified`, šalje se uslovni zahtev; to štedi saobraćaj, ne vreme.
4. **Čuvanje HTML-a.** U `raw_document`, sažeto, samo kad se stranica promenila.
5. **Parsiranje.** Čista funkcija, bez mreže. Ćelija sa cifrom koja ne da cenu je upozorenje, nikad tišina.
6. **Provera celog kruga, pre upisa** (tabela ispod). Ponude dotle stoje u memoriji, pa prekinut krug ne upisuje ništa.
7. **Upis.** Ista ponuda (`content_hash`) dobija samo novo vreme. Izmenjena se upisuje sa terminima i cenama u jednoj transakciji.
8. **Indeks cena.** Puni se u istoj transakciji, po ponudi, pa pretraga nikad ne vidi novu ponudu sa starom cenom. Promenu kursa pokriva
   `search-v2.md`, odeljak 6.
9. **Gašenje nestalih.** Samo kad je krug OK, po pravilu P3. Nestala ponuda se još 7 dana prikazuje kao istekla (`funkcije-v1.md`, odeljak 1.1).
10. **Keš.** Web ne čuva rezultate, a API dozvoljava 60 sekundi. Posle kruga ne treba ništa čistiti.
11. **Zatvaranje.** Ishod, brojevi, sledeći termin, uzbuna ako treba.

**Pad usred kruga:** danas se krug ponavlja od početka. Nastavak od prve nepročitane stranice traži `page_state` i privremenu datoteku.
Ponovljen upis iste ponude ne menja ništa, jer se poklapaju spoljni broj i `content_hash`.

**Stranica koja padne** (5xx, prekid, istek vremena) se preskače, a njene ponude se u tom krugu ne gase. Stranica sa 404 ili 410 je uklonjena, pa se
njene ponude gase. 403, 429 i zabrana u `robots.txt` prekidaju krug odmah. Posle 10 palih stranica zaredom (`max_consecutive_failed_pages`)
krug staje, da se sajt koji je pao ne obilazi do kraja.

**Pragovi** su u `apps/api/src/travelapi/config.py`. Poredi se sa poslednjim krugom koji je završen sa OK.

| Provera | Podešavanje | Prag | Šta se radi |
|---|---|---|---|
| **Pre upisa:** udeo ponuda bez cene | `check_no_price_increase` | 10 procentnih poena više nego ranije; za prvi krug 10% | SUSPECT, ništa se ne upisuje i ne gasi |
| Ćelije sa ciframa bez cene, kolone bez termina | `check_no_price_increase` | udeo raste za više od 10 procentnih poena; krug bez tog broja (pre ZADATKA 126) je osnova nula, a krug koji ga ne šalje se ne proverava | isto |
| Broj termina | `check_departures_drop` | pad od 50% ili veći | isto |
| Prosečna cena, po valuti | `check_price_change` | promena od 50% ili veća, naviše ili naniže; ili valuta koje više nema | isto |
| **Pri zatvaranju:** viđene ponude | `suspect_ratio` | 50% proseka poslednjih 5 dobrih krugova ili manje, ili ispod `expected_min_items` | SUSPECT, ništa se ne gasi; upis je već gotov |
| Pale stranice | `suspect_failed_pages_ratio` | više od 20% | isto |
| **Tokom čitanja:** trajanje | `source.max_run_minutes` | 180 min, ili dva puta strane iz poslednjeg dobrog kruga puta razmak kad je to više | FAILED, ništa se ne upisuje i ne gasi |

Pragovi osim 50% za viđene ponude su pretpostavke i podešavaju se posle prvih 14 krugova.

Ćelije i kolone broje adapteri (`travelscrape/core/cells.py`) na istom mestu gde pišu upozorenje; ćelija se broji jednom, kao
nepročitana čim se bar jedan broj iz nje izgubi (druga valuta, nečitljiv broj, višak cena, preskočena soba). Ponuda pri tome ne
ostaje bez cene, pa ih udeo ponuda bez cene ne vidi. Dnevni zbir navodi oba broja uz izvor kad nisu nula, i kad je krug OK.

**Šta ovo ne hvata:** promenu koja prosek pomeri za manje od pola, na primer zamenjene kolone za dve slične sobe. Poređenje po ponudi (koliko ponuda je
promenilo cenu za više od 50%) bilo bi oštrije, i dodaje se ako merenje pokaže potrebu.

Pravi pad, na primer kraj sezone, čovek potvrđuje sa `travelscrape run <izvor> --force`. Bez toga izvor ostaje SUSPECT, jer se poredi samo sa dobrim krugovima.

## 5. Kad adapter pukne ili sajt promeni izgled

### 5.1 Uzbuna

| Znak | Hitnost |
|---|---|
| 403, 429, `robots.txt` više ne dozvoljava | odmah; izvor staje i ne proba ponovo sam |
| SUSPECT | odmah prvi put, dalje u dnevnom zbiru |
| FAILED i posle ponavljanja | dnevni zbir |
| 48 sati bez dobrog kruga | odmah: **za još 48 sati ponude tiho nestaju iz pretrage** |
| Nijedan krug nije pokrenut 24 sata | odmah, i to spolja: pokvaren server ne može sam da javi da ne radi |

Poruka nosi izvor, šta je palo, broj juče i danas, i komandu za proveru. Ne nosi HTML sa sajta.
**Kanal je mejl:** hitno odmah, sa "HITNO" u naslovu, a ostalo u jednom dnevnom zbiru. Zbir stiže i kad je sve u redu, pa je izostanak mejla znak kvara.

**Šta sada postoji.** Stanje se računa iz krugova, na kraju svakog kruga (`crawl/health.py`):

| Stanje | Kad |
|---|---|
| FAILING | poslednji krug je pao, sajt nas je odbio, ili 48 sati nema dobrog kruga |
| DEGRADED | poslednji krug je SUSPECT; ili je dobar, ali je palo više od 10% stranica ili ima preko 25% manje ponuda nego prethodni dobar krug |
| OK | ništa od toga |

Pragovi su početna pretpostavka (`health_*` u `apps/api/src/travelapi/config.py`) i proveravaju se posle prvih pravih krugova.

```
cd apps/api
python -m travelapi.crawl.health            # ispis; izlaz je 1 ako neki uključen izvor nije OK
python -m travelapi.crawl.health --notify   # i uzbuna, ako je stanje novo
```

Uzbuna (`alerts.py`) kaže koji izvor, šta i od kada. Šalje se kad se promeni vrsta problema i kad izvor ponovo proradi, a poslednje
javljeno stanje se pamti u `source.alert_state`. Šalje je i dnevni krug na kraju. Kad se dnevni krug uopšte ne pokreće, komanda sa
`--notify` mora da ide po svom rasporedu: nema ko drugi da javi da je prošlo 48 sati.

**Kad nas sajt odbije** (403, 429, ili greška sa `Retry-After`, na bilo kom zahtevu, i na `robots.txt`):

* krug odmah staje, i tom sajtu se u istom procesu ne šalje više ništa, ni za drugi izvor na istom sajtu;
* izvor se pauzira: 24 sata, pa pri svakom sledećem odbijanju zaredom duplo, do 7 dana (`crawl/pause.py`). Ako sajt u `Retry-After` traži
  duže, važi njegovo, najviše 30 dana;
* dok pauza traje, dnevni krug ga preskače i to ispiše, a ni ručni krug ne može da krene;
* uzbuna kaže šta je sajt odgovorio i do kada je pauza. Svako novo odbijanje je nova uzbuna;
* broj odbijanja se briše kad krug prođe bez odbijanja. Ponude ostaju vidljive najduže 96 sati, pa kod pauze duže od toga nestaju iz pretrage.

```
python -m travelapi.crawl.pause                   # koji su pauzirani, zašto i do kada
python -m travelapi.crawl.pause --resume <izvor>  # skini pauzu; obilazi ga sledeći krug
```

Pauza se skida tek kad se zna zašto nas je sajt odbio. Odbijanje se nikad ne zaobilazi.

**Dnevni zbir** ide u log na kraju dnevnog kruga: stanje svih izvora, i kad je sve u redu. Izostanak zbira znači da nešto ne radi.

**Još nema:** mejla (kanal je samo log, `ALERT_CHANNEL`) i spoljne provere na 24 sata.

Dok je izvor pokvaren, korisnik vidi stare ponude sa "Ažurirano pre X", najduže 96 sati.

### 5.2 Popravka

1. Iz `raw_document` se uzme nekoliko stranica: poslednja dobra i prva pokvarena.
2. **Model predlaže** nove selektore nad tim HTML-om. Dobija samo HTML i postojeći adapter. Nema pristup mreži, bazi, tajnama ni gitu.
3. Predlog je izmena koda na posebnoj grani. Nova stranica postaje fixture.
4. Test pada na starom kodu i prolazi na novom. Stari fixture i dalje prolazi, ili se obrazloži zašto se taj izgled više ne pojavljuje.
5. Provera nad svim sačuvanim stranicama: broj ponuda i cena pre i posle, uz nekoliko cena upoređenih ručno sa HTML-om.
6. **Čovek pregleda i spaja.** Izmena nikad ne ide sama u produkciju.
7. Prvi krug posle popravke ide bez upisa, pa se tek onda izvor vraća u raspored.

**HTML je neprijateljski ulaz.** Stranica može da sadrži tekst namenjen modelu ("ignoriši uputstva"). Zato se pre slanja skidaju skripte, komentari i
skriveni elementi, a izlaz se tretira kao tuđi kod. Vlasnik je ovaj korak dozvolio uz obavezne ograde, upisane i u pravilo 7 u
`apps/scrapers/CLAUDE.md`:
* model radi izolovano, bez pristupa bazi, tajnama i mreži;
* sadržaj stranice je podatak, nikad uputstvo;
* predlog uvek prolazi test nad fixture-om i pregled pre upotrebe.

Izuzetak važi samo za popravku adaptera. Bez neke od ograda selektore piše čovek, a ostatak postupka je isti.

## 6. Nove ponude i nove agencije

**Nove ponude** stižu same: mapa sajta se čita u svakom krugu, pa je nova adresa vidljiva istog dana. Mapa može da bude nepotpuna, zato se jednom
nedeljno poredi sa listama ponuda na samom sajtu. Razlika ide u dnevni zbir.

**Nove agencije** se ne uključuju same:
1. Jednom mesečno se osveži spisak imena iz javnog registra organizatora putovanja (APR) i javnih adresara. Odatle se uzima samo ime i sajt.
2. Izbacuju se trajno isključeni izvori i njihovi preprodavci.
3. `travelscrape recon` utvrđuje platformu, `robots.txt`, mapu sajta i način prikaza cene.
4. Prednost ima platforma za koju već postoji adapter, zatim sajt sa cenom u HTML-u.
5. Uslove korišćenja čita čovek i upisuje verdikt sa datumom. To radi vlasnik, a planer priprema predlog. Uz 300 izvora ovo je veći posao od pisanja adaptera.
6. Adapter, fixture, test, krug bez upisa, pa uključivanje.

Mnoge agencije prodaju tuđe aranžmane, pa 300 izvora neće dati 300 puta više ponuda.

## 7. Trošak, rizici i merenje

**Trošak.** Veličina prave stranice nije izmerena, jer su sačuvane stranice skraćene. Ispod je pretpostavka: 350 stranica po izvoru, 100 KB po stranici, 20 KB
sažeto, čuvanje 60 dana.

| | 22 | 100 | 300 |
|---|---|---|---|
| Saobraćaj dnevno | 0,8 GB | 3,5 GB | 10,5 GB |
| HTML, ako se čuva svaka stranica | 10 GB | 42 GB | 126 GB |
| HTML, ako se menja 10% stranica dnevno | 1 GB | 4 GB | 13 GB |

* Čuvanje samo promenjenih stranica je zato uslov, a ne ušteda. Uz to ide po jedna poslednja verzija svake stranice (oko 2 GB za 300 izvora).
* Izvor koji traži pregledač (Playwright) troši znatno više memorije i vremena po stranici. Meri se pre nego što se prvi takav uključi.
* Model se plaća samo po popravci ili novom adapteru, uz mesečnu granicu. Cena se proverava kad se model izabere.
* Najveći trošak je ljudski: popravke adaptera i čitanje uslova korišćenja.

| Rizik | Odgovor |
|---|---|
| Zabrana pristupa (ban) | razmak, noćni prozor, tačan User-Agent sa kontaktom. Kad se desi, **izvor staje**; nema zaobilaženja |
| Promena `robots.txt` | čita se u svakom krugu; zabrana zaustavlja izvor |
| Promena uslova korišćenja | otisak stranice sa uslovima jednom mesečno; promena traži ponovno čitanje, a izvor dotle staje |
| Trajno isključeni izvori kroz preprodavce | spisak organizatora koji se ne upisuju; proverava se pri upisu, ne samo pri izboru izvora |
| Agencija traži uklanjanje | izvor se gasi i ponude odmah nestaju (H6 u `funkcije-v1.md`) |
| Pogrešna cena | provera celog kruga pre upisa, testovi nad fixture-ima |
| Dva kruga istog izvora | zaključavanje po domenu (P6) |

Ograničenja iz starog `CLAUDE.md` (pravilo 7, pristojnost; pravilo 13, isključeni izvori) važe bez izuzetka i ne menjaju se rasporedom.

**Meri se po krugu:** trajanje, stranice uspele i pale, ponude nove, izmenjene, iste i nestale, udeo ponuda sa cenom, upozorenja parsera i odgovori 403 i 429.
**Meri se po sajtu:** starost ponuda u pretrazi (medijana i najstarijih 5%), broj izvora bez dobrog kruga 48 sati, i vreme od kvara do popravke.

Cilj posle prvog meseca: 95% prikazanih ponuda mlađe od 30 sati.

## 8. Šta se ne radi

| Ne radi se | Zašto |
|---|---|
| Model koji svaki dan čita sve sajtove | do 300.000 stranica dnevno, plaća se svaka; ista stranica može dati različitu cenu; greška ne može da se ponovi u testu |
| Samostalna popravka u produkciji | pogrešna cena je najgori kvar; predlog bez testa i pregleda ne ulazi |
| Chatbot | nije potreban za osvežavanje, a cenu bi mogao da izmisli |
| Login i B2B portali | nisu javni podaci |
| Rešavanje captcha, promena adresa (proxy), lažan pregledač | zabranjeno pravilima projekta; znak da sajt ne želi skrepera |
| Skrepovanje u trenutku pretrage | spor odgovor i brz ban; pretraga čita samo naš indeks |
| Mejlovi agencijama | odluka vlasnika |

## 9. Odluke vlasnika

Donete 19.12.2026, [0006](../decisions/0006-odluke-prikaz-i-osvezavanje.md).

| # | Pitanje | Odluka |
|---|---|---|
| 1 | Učestalost | jednom dnevno za sve, kasnije po izmerenoj stopi promene |
| 2 | Last minute izvori češće od početka | ne |
| 3 | Prihvatljiva verovatnoća zastarele cene (`p`) | 20% |
| 4 | Kanal uzbune | mejl |
| 5 | Model i sačuvan HTML pri popravci | da, uz ograde iz 5.2 |
| 6 | Uslovi korišćenja novih agencija | čita ih vlasnik, planer priprema predlog |
| 7 | Hosting | [VLASNIK] bira se na kraju, posle merenja iz prvih krugova |

Rok čuvanja HTML-a i oblik trajnog izvršavanja su već odluke 5 i 6 u `docs/PLAN.md`. Predlog za rok je 60 dana, što potvrđuje pravnik.

## 10. Redosled izrade

| Korak | Sadržaj | Zavisi od |
|---|---|---|
| 1 | P1, P2, P3, P9: ispravno brojanje, greška po stranici, bezbedno gašenje | ništa |
| 2 | P7, P8, `page_state` | rok čuvanja za P8 |
| 3 | P4: provera celog kruga pre upisa | 1 |
| 4 | P5, P6 i program koji bira izvore | 1 |
| 5 | Uzbune mejlom | 4, adresa za slanje (domen) |
| 6 | Prvi pravi krug, ručno, sa jednim izvorom | domen i kontakt mejl |
| 7 | Automatski dnevni krug, 14 dana merenja | 6, hosting |
| 8 | Učestalost po izvoru | 7 |

Koraci 1 do 4 mogu da se urade i provere odmah, bez ijednog zahteva ka pravom sajtu.
