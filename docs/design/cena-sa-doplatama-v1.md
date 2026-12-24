# Cena sa obaveznim doplatama

Status: izrada 1 do 10 je urađena (V31 do V34). Odluka vlasnika 24.12.2026: istaknuta cena sadrži i obavezne doplate. Menja „Doplate nisu uračunate“ iz
[search-v1.md](search-v1.md), odeljak 3.

## 1. Šta danas imamo

| Gde | Obaveznih doplata |
|---|---|
| Fixture-i (Oktopod, Sole Azur) | **0**, i nijedan pomen takse u njima. Fixture-i su samo tabele cena, pa to ne dokazuje da ih agencije nemaju |
| Adapteri | Oktopod čita samo klimu, a ona je opciona. Sole Azur ne čita doplate |
| `docs/recon` | **6** kod dve agencije: 5 sa iznosom, 1 bez njega |

| Primer iz recon-a | Jedinica | Plaća se | Zamka |
|---|---|---|---|
| 1A Travel, gradska taksa: 5\* 5 €, 4\* 4,5 €, 3\* 4 € | osoba, noć | licu mesta | zavisi od kategorije, bez zvezdica je nepoznat; piše „po danu“, čitamo kao noć |
| 1A Travel, avio-takse: 29 + 21 = 50 €, i 29 + 23 = 52 € (dva hotela) | osoba | agenciji | zbir i delovi stoje u istoj rečenici; deo „YQ“ je promenljiv |
| 1A Travel, boravišna taksa 12 TND | osoba, noć | licu mesta | za TND nemamo kurs |
| Kontiki, ekološka taksa 0,5 do 4 € po kategoriji | **soba**, noć | izvor ne kaže | u starijem cenovniku 1,5 do 10 € |
| Kontiki, putno osiguranje za EU | nije navedeno | nije navedeno | obavezno, a bez iznosa |

Avio-takse su kod 1A Travel oko 50 € na 580 €. Bez njih poređenje sa autobuskom ponudom vara. Viza zavisi od pasoša, pa nije obavezna doplata.

## 2. Računanje

Oznake: `P` putnici (odrasli i deca), `N` noćenja, `S` sobe iz rešenja solvera.

| Jedinica | Množi se sa | Primer: 2 odrasla i 1 dete, 10 noći, 1 soba, iznos 2 € |
|---|---|---|
| `PER_PERSON` | P | 6 € |
| `PER_PERSON_PER_NIGHT` | P × N | 60 € |
| `PER_UNIT` | S | 2 € |
| `PER_UNIT_PER_NIGHT` | S × N | 20 € |
| `PER_BOOKING` | 1 | 2 € |

* **Doplata po sobi menja izbor soba, pa ulazi u solver.** Primer: dve sobe po 200 € ili apartman za 420 €, taksa 10 € po sobi i noći, 10 noći. Bez takse su jeftinije
  dve sobe (400), a sa njom apartman (520 prema 600). Ostale jedinice ne zavise od rasporeda i dodaju se posle. Ključ zapamćenih rešenja (`_solve_key`) mora da sadrži i doplatu po sobi.
* **Broje se stvarni putnici**, ne najmanji broj plativih (`min_paying`).
* **Deca.** Kad agencija ne kaže, doplata se računa i za svako dete i bebu, uz napomenu. Tako je i sa cenom ležaja: radije precenimo. Druga mogućnost, da se deca ne
  računaju, dala bi cenu nižu od stvarne; 1A Travel piše da i deca do 2 godine plaćaju 50 €. Kad neki izvor navede uzrast, dodaje se polje „plaća se od godine“.
* **Termin i ponuda.** Doplata ponude važi za sve termine. Ako termin ima doplatu istog koda, ona **zamenjuje** onu sa ponude, ne sabira se. Kod `OTHER` se poredi i ime. Dve
  doplate istog koda na istom nivou se sabiraju (dva aerodroma); potpuno iste su jedna, uz upozorenje.
* **Termin bez noćenja.** Broj noćenja uvek postoji, jer se računa iz datuma, ali može biti 0. Doplata po noći je tada nepoznata, a ne nula.
* **Nepoznato** je: nema iznosa, nema kursa, „od 5 €“, iznos zavisi od nečeg što ne znamo. Ne ulazi u zbir, ali se ispisuje. Iznos 0 je poznat i znači da se ne plaća.
* **Druga valuta.** Svaka doplata ostaje u svojoj valuti; zbir se računa u dinarima iz nezaokruženih delova i zaokružuje jednom. Kad je sve u jednoj valuti, nema preračunavanja.
  U razlaganju stoji i iznos agencije, pa se vidi šta je preračunato.
* **Taksa koja je već u ceni.** Adapter tada ne sme da je pošalje. Svaki adapter dobija test nad tekstom „uračunato u cenu“, a prijem upozorava kad `raw_text` obavezne
  doplate sadrži „uračunat“ ili „uključen“.
* **Podrazumevane vrednosti moraju da nestanu.** `SurchargeIn` bez navedene vrste i jedinice danas postaje obavezna i po osobi. Do sada je to bio samo pogrešan tekst, a od sada
  bi bila pogrešna cena. Vrsta, jedinica i mesto plaćanja postaju obavezna polja.
* **Mesto plaćanja** može biti i `NOT_STATED`: izvor ne kaže. Takva doplata ulazi u ukupno, a u razlaganju je treći deo, ni agenciji ni na licu mesta.
* **Iznos bez valute** se upisuje u valuti ponude, uz upozorenje na prijemu.
* **Prevoz druge agencije** sa decom se računa kao cena jednog sedišta puta broj putnika. Doplata `PER_BOOKING` ne sme da prođe kroz to množenje.

## 3. Redosled „od najniže“ i nepoznata doplata

| Mogućnost | Dobro | Loše |
|---|---|---|
| **A. Po poznatom zbiru, sa oznakom** | ništa se ne gubi; redosled prati broj koji se vidi | ponuda koja prećuti iznos stoji više nego što bi trebalo |
| B. Posle svih sa potpunom cenom | prećutkivanje se ne isplati | jedno osiguranje bez iznosa šalje celu agenciju na kraj; lista ima dva niza cena, a filter i redosled se ne slažu |
| C. Procena iznosa | jedan niz | izmišljena cena; odbačeno |

**Preporuka: A.** Kod iste cene prvo ide ona bez nepoznate doplate, i među ponudama i među terminima iste ponude. Filter „do 1.000 €“ je propušta, ali oznaka stoji uz cenu.

Ostaje rizik koji ni jedna mogućnost ne rešava: agencija koja doplatu **uopšte ne pomene** izgleda jeftinije. Zato tekst kaže „doplate koje agencija navodi“, nikad „sve je uračunato“.

## 4. Zbir u indeksu ili pri upitu

Izmereno 24.12.2026. nad izmišljenim skupom, 20 izvora, 84.000 termina, doplata u polovini ponuda (medijana, ms). Sve tri verzije sa doplatama daju isti broj ponuda i istu prvu stranu.

| Pretraga | Danas, bez doplata | **U indeksu** | Pri upitu, zbir po ponudi | Pri upitu, podupit po terminu |
|---|---|---|---|---|
| Hanioti | 52 | **54** | 79 | 61 |
| Grčka | 75 | **82** | 115 | 101 |
| bez mesta | 408 | **387** | 553 | 714 |
| bez mesta, do 1.000 € | 166 | **166** | 277 | 647 |

**Preporuka: indeks.** Jedini ne usporava, a jedini može i da uračuna doplatu po sobi u izbor soba. Tabela raste sa 174 na 179 MB. Nove kolone u `departure_price_index`:

* `surcharge_amount`: poznate doplate u valuti ponude;
* `surcharge_other`: poznate doplate u drugim valutama, po valuti; skoro uvek prazno;
* `surcharge_other_rsd`: njihov zbir u dinarima, da baza može da proveri `total_rsd`;
* `surcharges_unknown`: da li postoji nepoznata.

`total_amount` ostaje osnovna cena, a **`total_rsd` i `per_person_rsd` postaju iznosi sa doplatama**. Po `total_rsd` već rade redosled, filter, predlozi i izbor termina, pa se svi menjaju
zajedno. Stavke razlaganja se čitaju samo za prikazane redove. Pretraga sa decom ne koristi indeks, pa čita i doplate: 44 ms za najviše dozvoljenih 5.000 termina.

**Kurs.** Nov kurs menja sve redove jednim `UPDATE`; formula dobija `total_amount + surcharge_amount`. Ponude sa `surcharge_other` zavise od dva kursa, pa se posle toga ponovo računaju.
**Keš.** Bez izmene pravila: upis ponude i nov kurs već menjaju verziju podataka, a posle ponovnog računanja indeksa keš se briše.

## 5. Istorija i prelaz

* **Istorija cena** čuva objavljene cene po sobi, ne zbir, pa ova izmena ne pravi lažno poskupljenje. Doplate se ne beleže. Predlog: tabela `surcharge_history`, isto pravilo (nov red
  samo pri promeni), **pre prvog živog kruga**, jer se propušteni dani ne mogu nadoknaditi.
* **Prelaz:** migracija dodaje kolone sa nulom i ništa ne menja; pa nov API; pa `python -m travelapi.pricing.price_index` za sve ponude; pa web sa novim tekstovima. Računanje traje oko 90 ms po
  ponudi, za 100 agencija (35.000 ponuda) oko 50 minuta. Dok traje, stare i nove cene su pomešane, zato se radi **pre objave sajta**. Posle objave bi trebalo nadograditi bez mešanja.
* **Za pretraživače** (`structuredData.ts`) raspon cena sam prelazi na zbir. Termin sa nepoznatom doplatom se izostavlja, jer tamo ne može da stoji oznaka.

## 6. Tekstovi na sajtu

U listi stoji što manje teksta, a sve je u detaljima. Tvrdnja o doplatama stoji najviše jednom po strani.

| Gde | Nijedna ponuda nema obaveznu doplatu | Bar jedna ima (`surchargesInPrices`) |
|---|---|---|
| `pretraga/page.tsx`, ispod liste | Doplate nisu uračunate u cenu. | U cenu su uračunate obavezne doplate koje agencija navodi. |
| `OfferDetails.tsx`, uvod | Procena služi za poređenje i ne sadrži doplate. | Procena služi za poređenje i sadrži obavezne doplate koje agencija navodi. |
| `Comparison.tsx`, uvod | Procena za …, bez doplata. | Procena za …, sa obaveznim doplatama koje agencija navodi. |

| Gde | Kad | Tekst |
|---|---|---|
| Uz cenu: kartica, prevoz, isti smeštaj, poređenje (`lib/surcharges.ts`) | jedna nepoznata doplata | + putno osiguranje, iznos nije naveden |
| isto | više njih | + 2 doplate, iznos nije naveden |
| isto | iznos postoji, a nema kursa | + taksa, 240 TND; za više njih „+ 2 doplate, nisu preračunate“ |
| Detalji (`PriceBreakdown.tsx`) | bar jedna obavezna doplata | Osnovna cena 600 € · Avio-takse 100 € · Boravišna taksa 30 € · **Ukupno 730 €** · Agenciji 700 €, na licu mesta 30 € |
| isto | agencija ne kaže gde se plaća | za 30 € agencija ne navodi gde se plaća |
| Detalji | broj noćenja je veći od nule | 73,33 € po noćenju za sve putnike |
| Detalji, uvod | ima dece i uračunata je doplata po osobi | Doplate su računate i za decu, jer agencija ne navodi drugačije. |

Filter i isti smeštaj nemaju tvrdnju o doplatama. Naziv duži od 40 znakova se uz cenu skraćuje, a u detaljima stoji ceo.

## 7. Izrada, zadaci od oko pola sata

1. `SurchargeIn` bez podrazumevanih vrednosti, upozorenje za „uračunato“.
2. Čista funkcija za zbir: pet jedinica, deca, zamena po terminu, nula noći, nepoznato.
3. Doplata po sobi u solveru i u ključu rešenja.
4. Migracija i upis u indeks.
5. Drugi kurs: preračun, promena kursa, valuta bez kursa.
6. Pretraga: redosled kod iste cene, deca i broj soba, prevoz druge agencije.
7. Detalji, poređenje i isti smeštaj u API-ju; tipovi za web.
8. Web: kartica, filter, tekst ispod liste.
9. Web: razlaganje u detaljima i poređenju, strukturirani podaci, telefon i pristupačnost.
10. `surcharge_history`.
11. Ponovno računanje, provera brzine, dokumentacija.

Zadaci 2 do 9 idu na sajt zajedno, da tekst i broj ne budu u raskoraku. Adapteri nisu ovde: dok neki ne pošalje obaveznu doplatu, cene na sajtu ostaju iste.

## 8. Odluke vlasnika, 24.12.2026.

| # | Pitanje | Odluka |
|---|---|---|
| 1 | Ponuda sa doplatom bez iznosa | na svom mestu po ceni, sa oznakom |
| 2 | Doplata kad agencija ne pominje decu | računa se i za njih, uz napomenu u detaljima |
| 3 | „Uračunato: …“ na kartici | ne; razlaganje i cena po noćenju samo u detaljima |
| 4 | Tekstovi iz odeljka 6 | čekaju odobrenje |
