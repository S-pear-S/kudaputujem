# Uzori: šta preuzimamo od sajtova za poređenje cena

Status: predlog, čeka pregled. Nema koda. 20. decembra 2026.

**Merodavne su odluke vlasnika iz PORUKE 033** za predloge 1 do 7; gde se ovaj dokument razlikuje, važe one. Beleženje istorije cena je urađeno ([istorija-cena-v1.md](istorija-cena-v1.md)).

**Uzori:** Eponuda (proizvodi, Srbija), Trivago (hoteli) i opšti opisi sajtova za poređenje. Podatke o njima je prikupio planer sa javnih stranica (odeljak 6); ovde nisu ponovo proveravani.
**[VLASNIK]** traži odluku. **[TEH]** je tehničko. **[0006]** je već odlučeno. **Veličina** je broj zadataka od oko 30 minuta, gruba procena. Oznake kao B2 i E2 su iz [funkcije-v1.md](funkcije-v1.md).

## 1. Ukratko

* **Osnovu već imamo:** isti red posla (preuzmi, spoji, svedi cenu, rangiraj, pošalji kod prodavca) radi i kod nas, samo što podatke čitamo sa javnih stranica.
* **Najhitnije je čuvanje istorije cena.** Danas je **nemamo**: pri svakoj izmeni ponude stare cene se brišu i upisuju nove. Dan koji nije zabeležen ne može da se nadoknadi, pa beleženje treba da krene pre prvog živog kruga.
* **Najviše poseta donose stranice za pretraživače.** Kod Eponude oko 72% dolazi iz Google pretrage (procena Semrush). Kod nas stranice odredišta i hotela još ne postoje.
* **Lista ponuda ostaje glavni prikaz** (ADR 0005). Stranica hotela se dodaje kad bar dve agencije nude isti hotel.
* **Plaćanje po kliku ne uvodimo.** Klikovi se već broje bez ličnih podataka, pa će brojevi postojati ako se o poslovnom modelu bude odlučivalo.

## 2. Poređenje

| # | Obrazac | Kako rade oni | Kako radimo mi | Predlog | | Veličina |
|---|---|---|---|---|---|---|
| U1 | Istorija cena | Eponuda nudi praćenje cene, Trivago indeks cena po destinaciji | Ne postoji. `price_option` i indeks cena drže samo poslednje stanje | Beležiti svaku promenu cene po terminu, odmah. Prikaz kasnije (3.1); prikaz posetiocu odbijen kao glavna funkcija, ADR 0006 tačka 33 (beleženje urađeno, S0 u `analitika-v1.md`) | beleženje [TEH], prikaz [VLASNIK] | 3 za beleženje, 3 za prikaz |
| U2 | Stranice za pretraživače | Stranica po proizvodu, hotelu i destinaciji | Postoji samo stranica ponude, a ona nestaje kad i ponuda | Prvo stranice odredišta (E2), zatim hotela (U3) (3.2); odbijeno, ADR 0006 tačka 33 | [VLASNIK] | 3 |
| U3 | Hotel kao glavni pojam | Trivago: jedna stranica hotela, cene svih partnera ispod. Eponuda: isti proizvodi u jednom | Red je ponuda jedne agencije. Na detaljima postoji odeljak „Isti smeštaj kod drugih agencija“ | Lista ostaje, stranica hotela se dodaje uz nju (3.3); stranica hotela odbijena, ADR 0006 tačka 33 | [VLASNIK] | 3 (B2), i 1 za broj agencija u redu (B3) |
| U4 | Prijava greške u ceni | Eponuda: dugme uz proizvod | Ne postoji | Dugme sa gotovim razlozima, bez naloga i bez teksta (3.4); odbijeno, ADR 0006 tačka 33 (umesto toga mailto „Javi grešku“ u podnožju, kad bude kontakt mejla) | [VLASNIK] | 3 |
| U5 | „Kako rangiramo“ | Eponuda javno tvrdi da plaćanje ne utiče na redosled | Redosled je po ceni, ali to nigde ne piše | Deo stranice „Kako radimo“ (H2) (3.5); H2 odbijen, ADR 0006 tačka 33 | [VLASNIK] | 1 |
| U6 | Podaci direktno od prodavca (feed) | Osnovni način i kod Eponude i kod Trivaga | `acquisition_mode = FEED` postoji u bazi, ali uvoz ne postoji. Agencije se ne kontaktiraju | Samo pasivno: ako se agencija sama javi (3.6); odbijeno kao glavna funkcija, ADR 0006 tačka 33 | [VLASNIK] | 1 za tekst; uvoz tek kad prva agencija pošalje podatke |
| U7 | Merenje klikova | Osnova za naplatu po kliku | Urađeno: vreme, ponuda i termin, bez oznake posetioca (`/go`, I2) | Zbir po agenciji i mesecu, samo za nas (3.7) | zbir [TEH], poslovni model [VLASNIK] | 1 |
| U8 | Spajanje istih proizvoda | Najteži deo posla, uz kvarove feedova | Samo po sigurnim pravilima; nejasno čeka potvrdu (ADR 0007) | Ništa novo. Naše pravilo je strože i takvo ostaje | [TEH] | 0 |
| U9 | Uporediva cena | Jedna valuta, sa porezima | Ukupna cena za traženi sastav; redosled preko RSD; obavezne doplate odvojene | Kurs NBS (zadatak 071). Doplata koja nije u ceni mora da piše uz cenu | [0006] | u zadatku 071 |
| U10 | Svežina | Eponuda osvežava više puta dnevno | Jednom dnevno, uz „Ažurirano pre X“ | Ostaje. Češće tek kad se izmeri koliko se cene menjaju | [0006] | 0 |
| U11 | Lista želja i obaveštenje o ceni | Uz nalog ili mejl | Nema. Poređenje do 4 ponude stoji u adresi i može da se pošalje | Ne uvodi se, jer traži lične podatke (ADR 0004) | [0006] | 0 |

## 3. Detalji

### 3.1 Istorija cena (U1)

* **Šta imamo:** termin koji nestane ostaje u bazi sa poslednjom cenom. To je jedna cena, a ne istorija.
* **Beleženje:** nov red samo kad se cena termina promeni: termin, sastav, iznos, valuta i vreme. Cena koja se nije promenila ne zauzima prostor. Iznos se čuva u valuti agencije, da promena kursa ne izgleda kao promena cene.
* **Šta nije promena cene:** ispravka adaptera ili pravila za računanje. Takva promena mora da se označi, inače grafikon pokazuje pojeftinjenje kojeg nije bilo.
* **Prikaz:** po terminu na stranici ponude, a po smeštaju tek na stranici hotela. Termini se ne mešaju: jul i septembar nisu ista cena. Grafikon ima smisla tek posle nekoliko nedelja krugova.
* **Lični podaci:** nema ih.
* Šta od toga ide u meni „Analitika“ je zadatak 064.

### 3.2 Stranice odredišta i hotela (U2)

* Stranica odredišta ima stalnu adresu i ne zavisi od jedne agencije, pa može da raste u pretraživaču. Ponude dolaze i prolaze.
* Sadržaj su samo podaci koje imamo: ponude, raspon cena, meseci i agencije. Izmišljen opis mesta se ne piše.
* Odredište bez ponuda ne ide u mapu sajta.
* Stranica hotela ide u pretraživač kad ima bar dve agencije ili više ponuda; inače ponavlja stranicu ponude.
* Može da se pravi odmah, ali koristi tek posle objave. Mapa sajta, naslovi i kanonski linkovi za postojeće strane su u zadatku 072.

### 3.3 Stranica hotela ili lista ponuda (U3)

| | Lista ponuda (danas) | Hotel kao glavni pojam (Trivago) |
|---|---|---|
| Prednost | Najjeftinije se odmah vidi; radi i kad hotel nije prepoznat | Jedan hotel se ne ponavlja; agencije su jedna ispod druge |
| Mana | Isti hotel zauzima više redova | Pogrešno spajanje daje cenu tuđeg hotela; aranžman nije samo hotel |

**Predlog:** lista ostaje, a hotel dobija svoju stranicu sa svim agencijama i terminima. Razlozi:

* Kod nas se prodaje aranžman. Dve cene za isti hotel mogu da se razlikuju po prevozu, usluzi i broju noći, pa razlike moraju da pišu uz cenu.
* Dva uključena izvora u sačuvanim stranicama nemaju nijedan zajednički hotel, pa se to danas ne može ni probati.
* Adresa hotela mora da preživi spajanje: kad se dva zapisa spoje, stara adresa vodi na novu.

### 3.4 „Prijavi grešku u ceni“ (U4)

* Posetilac bira razlog: cena na sajtu agencije je drugačija, termina više nema, pogrešan smeštaj ili link ne radi.
* Upisuju se samo ponuda, termin, razlog i vreme. Polja za tekst nema, jer bi u njega neko upisao ime ili telefon.
* **Prijava nikad sama ne menja ni cenu ni prikaz.** Služi nama: više prijava za isti izvor znači da adapter verovatno greši.
* Zaštita od zatrpavanja je ista kao kod klikova: jedan posetilac po ponudi jednom dnevno, uz opšte ograničenje zahteva.
* Opšta prijava greške na sajtu je odvojena. Za nju je u [bezbednost-v1.md](bezbednost-v1.md), odeljak 8, predložen mejl.

### 3.5 „Kako rangiramo“ (U5)

Danas je tačno, i može da se objavi:

* redosled je po ukupnoj ceni za traženi broj putnika, od najniže, dok posetilac ne izabere drugačije;
* istekle i popunjene ponude su iza aktivnih;
* broj klikova ne utiče na redosled;
* nijedna agencija nam ne plaća.

Stranica treba da kaže i šta ne znamo: cena je procena, osvežava se jednom dnevno, a pokrivene su samo uključene agencije. Ako se ikad uvede plaćanje, stranica se menja pre toga, a ne posle.

### 3.6 Podaci od agencije (U6)

* **Pasivno znači:** na stranici „Za agencije“ (H5) piše da agencija može sama da pošalje podatke, i u kom obliku. Mi ne pišemo prvi (`docs/STRATEGIJA-IZVORA.md`).
* Dobit: tačna cena, zvezdice i slobodna mesta, bez kvarova kad se sajt promeni.
* Cena: neko mora da odgovara agencijama, a podaci prolaze iste provere kao skrepovani.
* Agencija koja šalje podatke nema prednost u redosledu.

### 3.7 Klikovi (U7)

* Zbir po agenciji i mesecu govori koliko posetilaca kome šaljemo. To je osnova za svaki budući razgovor o modelu, a ne traži ništa novo od posetioca.
* Klik nije kupovina. Koliko ljudi je kupilo ne znamo, i bez saradnje sa agencijom ne možemo da saznamo.
* Broj može da se naduva, pa za naplatu ne bi bio dovoljan bez dodatne provere.

## 4. Šta ne preuzimamo

* **Redosled koji zavisi od plaćanja**, ni označen ni neoznačen.
* **Naloge, listu želja i obaveštenja mejlom**: traže lične podatke (ADR 0004).
* **Pritisak na kupca** („još 2 sobe“): taj podatak nemamo.
* **Spajanje po sličnosti imena** da bi spisak izgledao kraće (ADR 0007).

## 5. Odluke i redosled

| # | [VLASNIK] Pitanje | Predlog | Kada |
|---|---|---|---|
| 1 | Da li se istorija cena prikazuje posetiocu? | Da, po terminu. Beleženje ne čeka ovu odluku | prikaz posle nekoliko nedelja krugova |
| 2 | Stranice odredišta? | Da, pre hotela | pre objave |
| 3 | Stranica hotela uz listu, a ne umesto nje? | Da | kad dve agencije imaju isti hotel |
| 4 | Dugme „Prijavi grešku u ceni“ sa gotovim razlozima, bez teksta? | Da | pre objave |
| 5 | Javna stranica „Kako radimo“ sa pravilima redosleda? | Da | pre objave |
| 6 | Primamo li podatke od agencije koja se sama javi? | Da, samo pasivno | uz domen i kontakt mejl |
| 7 | Poslovni model po kliku? | Ne sada. Samo brojati | kad bude poseta |

**Prvi zadatak bi bio beleženje cena (U1)**, jer jedino tu čekanje trajno gubi podatke. Mora da bude gotovo pre prvog živog kruga.

## 6. Izvori

Prikupio planer: eponuda.com (`/kako-radimo`, `/faq`, `/za-prodavce`), javne stranice Trivaga, procena poseta Semrush, programminginsider, proxidize i članak „Comparison shopping website“ na Vikipediji.
