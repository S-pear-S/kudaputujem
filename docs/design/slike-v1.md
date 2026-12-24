# Slike mesta i smeštaja

Status: predlog, ništa nije napravljeno. Odluka vlasnika ([0006](../decisions/0006-odluke-prikaz-i-osvezavanje.md), tačka 38): slike dolaze uz novi izgled, prvo mesta;
slike smeštaja kad postoji dozvola ili licenca; mapa kasnije.
Pravni deo je predlog za proveru sa pravnikom, ne pravni savet.

## 1. Odakle slike

| Šta | Izvor | Uslov |
|---|---|---|
| Mesta i zemlje | Wikimedia Commons, licence CC0, javno vlasništvo, CC BY i CC BY-SA | navesti autora i licencu, sa linkom na oboje; licenca se čita na strani **svake** slike, jer Commons za nju ne garantuje |
| Mesta i zemlje | sopstvene fotografije ili naručene od fotografa | pisana saglasnost autora za objavu na sajtu |
| Smeštaj | hotel ili agencija koji nam **sami** pošalju slike i dozvolu | pisana dozvola: ko daje, za koje slike, da li sme na sajt i u oglase, do kada |
| Smeštaj | kupljena ili ugovorena licenca (npr. od dobavljača sadržaja za hotele) | ugovor dozvoljava prikaz na sajtu kao što je naš; cenu tek treba proveriti |

**Ne koristi se:** slike sa sajtova agencija (i verdikt za oba izvora to zabranjuje, V7), slike iz pretraživača, sa društvenih mreža i sa sajtova za rezervacije, i licence
sa oznakom NC (samo nekomercijalno) ili ND (bez izmena, a mi sečemo i smanjujemo). Agencije se ne kontaktiraju, pa slike smeštaja čekaju da se neko javi sam ili da se
kupi licenca. **Uz novi izgled zato idu samo mesta.** Ispod slike mesta piše naziv mesta, da posetilac ne pomisli da je to hotel.

CC BY-SA traži istu licencu za izmenjenu sliku. Zato isečak nosi istu oznaku i nikad se ne spaja sa drugom slikom ili tekstom u jednu.

## 2. Šta se čuva uz sliku

Nova tabela, bez veze sa poljem `images` koje danas prima adapter (ono ostaje prazno i ne prikazuje se).

| Polje | Primer |
|---|---|
| čega je slika | mesto ili smeštaj, `id` |
| izvor | adresa strane sa koje je preuzeta, ili "poslao hotel" |
| autor i tekst potpisa | kako autor traži da bude naveden |
| licenca i adresa licence | `CC BY-SA 4.0` |
| dozvola | ko ju je dao, kada, do kada važi, gde stoji pismo (samo za smeštaj) |
| datum preuzimanja i heš originala | dokaz šta je preuzeto; ista slika se ne unosi dvaput |
| pregled | ko, kada, odobreno ili odbijeno i zašto |
| opis za čitač ekrana | "Plaža u Haniotiju" |

Baza odbija odobrenu sliku bez izvora, autora, licence ili datuma, kao što izvor ne može da se uključi bez verdikta. Kad dozvola istekne, slika prestaje da se prikazuje sama.

## 3. Pregled i uklanjanje

* **Ručno pre prikaza:** nova slika je "na čekanju" i ne vidi se. Vlasnik proverava: da li je to mesto, da li je licenca na izvornoj strani ista, ima li lica u prvom planu,
  tuđeg znaka ili vodenog žiga. Za mesta je to jedan pregled po mestu, jer se slike ne menjaju.
* **Uklanjanje na zahtev:** jedna komanda sakrije sliku odmah, obriše sve veličine i keš, i zapamti heš da se ne vrati. Rok je isti dan, kao za agenciju
  ([UKLANJANJE-AGENCIJE](../UKLANJANJE-AGENCIJE.md)). Zapis o izvoru i razlogu ostaje, slika ne.
  Sakriva se i pre provere ko traži: slika manje nije šteta.

## 4. Kartica ponude sa slikom i bez nje

Većina smeštaja neće imati sliku, pa je kartica bez slike **osnovna**, a slika je dodatak.

| | Bez slike | Sa slikom smeštaja |
|---|---|---|
| Raspored | tekst levo, cena i dugme desno, preko cele širine | isto, a slika je levo od teksta |
| Tekst i cena | ime, zvezdice, termin, prevoz, usluga, agencija; cena | isti podaci, istim redom i istom veličinom slova |
| Računar | nema praznog mesta gde bi slika bila | slika 200 × 150 px (4:3) |
| Telefon | ništa iznad imena | slika 96 × 96 px uz ime, a ne preko cele širine, da na ekran stane isto ponuda |
| Čitač ekrana | ništa | slika se preskače, jer ime hotela stoji odmah do nje |

* **Slika mesta nikad ne stoji na kartici**, ni umesto slike hotela: posetilac bi pomislio da gleda taj hotel. Ona stoji jednom, iznad rezultata, sa imenom mesta ispod.
* Nema sive kutije "nema slike", crteža hotela ni slike drugog objekta iz istog lanca ili mesta.
* Kartice sa slikom i bez nje stoje u istoj listi, pa ime i cena moraju da budu na istom mestu. Zato se širina teksta menja, a cena ostaje uz desnu ivicu.
* Slika ne utiče na redosled ponuda i ne ističe ponudu: nema većeg okvira ni oznake.
* Kad slika ne stigne, ostaje kartica bez slike, a ne prazan okvir.
* Detalji: slika smeštaja na vrhu ako postoji, inače strana počinje imenom. Slika mesta može niže, uz ime mesta.

Mere su predlog za novi izgled, ne odluka.

## 5. Veličine, disk i saobraćaj

Tri širine: 400 (kartica), 800 (telefon) i 1600 px (vrh strane). Format AVIF, uz WebP za starije pregledače. Prave se jednom, pri odobrenju. Original se čuva van
javnog foldera.

Pretpostavke, nisu merene: 25, 70 i 180 KB po širini, oko 275 KB za sve tri u jednom formatu (550 KB u dva), original 1,5 MB. Smeštaja: 100 agencija, 35.000 ponuda, oko 14.000 objekata.

| | Slika | Bez originala | Sa originalima |
|---|---|---|---|
| 300 mesta, po jedna | 300 | 0,2 GB | 0,6 GB |
| 10% smeštaja, po 5 | 7.000 | 3,9 GB | 14 GB |
| svi smeštaji, po 5 | 70.000 | 39 GB | 144 GB |

Samo mesta staju na svaki server. Slike svih smeštaja ne staju na najmanji disk (75 do 80 GB) uz bazu i kopije, pa tada idu u poseban prostor za fajlove.

**Saobraćaj:** strana rezultata danas ima 36 KB. Jedna slika mesta dodaje do 180 KB, pa 20 TB mesečno nosi oko 90 miliona strana. Sa po jednom slikom od 25 KB na 20 kartica bilo bi oko
540 KB, odnosno 37 miliona. Ograničenje dakle nije server, nego telefon posetioca.

## 6. Kako strana ostaje brza

* Slike su sa našeg domena. Politika sajta (`img-src 'self'`) već zabranjuje tuđe, i tako ostaje: posetilac ne šalje svoju adresu trećima.
* Širina i visina su u HTML-u, pa strana ne skače. Slika ispod prvog ekrana se učitava tek kad joj se posetilac približi.
* Samo slika na vrhu detalja se učitava odmah; nijedna slika ne sme da odloži cenu.
* Ime fajla sadrži heš, pa pregledač čuva sliku godinu dana, a uklonjena slika više nema adresu.
* Granica koja se proverava u testu: najviše 200 KB slika pre pomeranja strane, na 390 px.

## 7. Mapa: šta čuvati već sada

Mapa se ne pravi sada. Da se kasnije ne radi dvaput, uz koordinate mora da se zna odakle su.

| Polje | `destination` | `accommodation` |
|---|---|---|
| `latitude`, `longitude` | postoje od V1, **prazne**: `geo.yaml` ih nema | postoje od V1; upisuje ih samo prvi upis objekta, a nijedan adapter ih danas ne šalje |
| izvor koordinate | **nema** | **nema** |
| datum i tačnost (tačan objekat ili samo mesto) | **nema** | **nema** |

**Predlog, jedna mala migracija kad se prvi put upisuje koordinata, ne pre:** `geo_source`, `geo_precision` i `geo_checked_at` u obe tabele, uz pravilo da koordinate bez izvora ne mogu da se
upišu, i da su obe popunjene ili obe prazne. Tada treba rešiti i da kasniji upis popuni prazne koordinate postojećeg objekta.

| Odakle | Sme li da se čuva |
|---|---|
| Wikidata, za mesta | da, CC0; potpis nije obavezan. **Predlog za mesta** |
| OpenStreetMap | da, uz "© OpenStreetMap"; ko od rezultata napravi bazu sa bitnim delom OSM-a, mora da je deli pod istom licencom |
| Google | **ne**: koordinate iz njihovog geokodera smeju da se čuvaju najviše 30 dana |
| Strana agencije | samo ako je koordinata javno prikazana i uslovi to dozvoljavaju; izvor je tada agencija |

Koordinata smeštaja koja je u stvari centar mesta mora da nosi oznaku "samo mesto". Inače bi mapa prikazala hotel tamo gde nije.

## 8. Pitanja za vlasnika

1. Ko pregleda slike? Predlog: vlasnik, jednom, oko 300 mesta.
2. Da li pravnik proverava potpise i obrazac dozvole zajedno sa ostalim pravnim tekstovima? Predlog: da.

Izvori, 24.12.2026: [Commons, korišćenje van Vikimedije](https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia),
[Wikidata, licenca](https://www.wikidata.org/wiki/Wikidata:Licensing), [OSM, licenca i pitanja](https://osmfoundation.org/wiki/Licence/Licence_and_Legal_FAQ),
[Google Maps, uslovi](https://cloud.google.com/maps-platform/terms/maps-service-terms/). Domaći zakon nije proveren: u martu 2026. je objavljen
[nacrt novog zakona o autorskom pravu](https://www.privreda.gov.rs/sites/default/files/documents/2026-03/NACRT%20ZAKONA%20O%20AUTORSKOM%20I%20SRODNIM%20PRAVIMA.pdf), pa neka pravnik proveri koji važi.
