# Dečje cene: šta preuzeti i kako pročitati

Status: priprema, 20.12.2026. Rađeno samo iz sačuvanih stranica i recon-a; nijedan sajt nije otvoren.
Osnov: ADR 0006 tačka 1, `search-v2.md` odeljci 4 i 5.1.

## 1. Šta danas znamo

**Ni za jednu od dve agencije ne znamo gde piše pravilo za decu, ni da li postoji.** U oba fixture-a i u oba
recon izveštaja deca se ne pominju.

To **nije** nalaz "agencija ne navodi". Fixture-i su isečeni, pa je pravilo moglo da ostane van njih:

| | Sole Azur | Oktopod |
|---|---|---|
| Sačuvano | `lm/display_prices.php`, 2 od 10 sekcija | `putovanje/vila-penny-hanioti/8339`, samo dve cenovne tabele, 5 od 13 i 5 od 19 termina |
| Izbačeno | 8 sekcija, adrese objekata, skripte | sve van tabela: opis, fusnota za `*`, doplata za klimu, forma za prevoz |
| Nikad sačuvano | stranica objekta, `/last-minute-grcka`, `/oup` | stranica hotela sa uslugom, opšti uslovi, `sitemap.xml` |
| Najverovatnije mesto pravila (pretpostavka) | stranica objekta: na njoj piše `CENA ARANŽMANA PO OSOBI` | tekst ispod tabela na stranici objekta, gde je i fusnota |
| Drugo moguće mesto (pretpostavka) | opšti uslovi putovanja | opšti uslovi putovanja |

Jedini trag o broju gostiju je kolona "Broj plativih osoba" kod Oktopoda. Ona ne kaže da li se dete broji.

## 2. Spisak stranica za preuzimanje

Tek kad vlasnik potvrdi domen i kontakt za User-Agent. Prvo `robots.txt`, pa redom. Adresa bez oznake je viđena ranije;
**[obrazac]** znači da se tačna adresa uzima sa stranice navedene u istom redu, ne pogađa se.

### Sole Azur

| # | Adresa | Zašto |
|---|---|---|
| S1 | `https://soleazur.rs/lm/display_prices.php` | Cela stranica: svih 10 sekcija, tekst oko tabela i adrese objekata za S3 do S5 |
| S2 | `https://soleazur.rs/last-minute-grcka` | Stranica koja učitava S1 u okvir; napomene mogu biti u njoj, a ne u cenovniku |
| S3 | `https://soleazur.rs/hoteli/vila-nikolas` | Jedina poznata adresa stranice objekta |
| S4 | **[obrazac]** `https://soleazur.rs/hoteli/<slug>`, iz S1: objekat sa sobom `+1` i oba prevoza (npr. Ridos house) | Pomoćni ležaj, i da li dete plaća isto uz autobus i uz sopstveni prevoz |
| S5 | **[obrazac]** isto, iz S1: objekat na Kefaloniji sa avio prevozom (npr. Andrew's studios) | Avio aranžman može imati drugo pravilo i cenu za bebu |
| S6 | `https://soleazur.rs/grcka-hoteli`, pa jedan hotel sa nje **[obrazac]** | Hotel, za razliku od apartmana, može imati cenu po uzrastu |
| S7 | `https://soleazur.rs/oup` | Uslovi, već korišćeni za verdikt (V7); tražiti odeljak o deci i definiciju uzrasta |

### Oktopod

| # | Adresa | Zašto |
|---|---|---|
| O1 | `https://www.oktopod.rs/sr/putovanje/vila-penny-hanioti/8339` | Ista stranica, ovog puta cela: tekst oko tabela, fusnota, klima, forma |
| O2 | `https://www.oktopod.rs/sitemap.xml` | Adrese za O3 do O6; stranice van `/sr/putovanje/` su kandidati za opšte uslove |
| O3 | `https://www.oktopod.rs/sr/grcka-hoteli/10`, pa jedan hotel sa nje **[obrazac]** `/sr/putovanje/<slug>/<id>` | Hotel sa uslugom: najveća šansa za cenu po uzrastu |
| O4 | `https://www.oktopod.rs/sr/grcka-apartmani/4`, pa jedan apartman druge vile **[obrazac]** | Provera da li je tekst isti na svakoj stranici ili se razlikuje po objektu |
| O5 | **[obrazac]** jedna stranica van Grčke, iz O2 | Da li drugo odredište ima drugo pravilo |
| O6 | **[obrazac]** opšti uslovi putovanja: link iz podnožja O1, inače iz O2 | Opšte pravilo; adresa nije poznata, a uslovi 19.12.2026. nisu nađeni |

Formu za prevoz na O1 samo sačuvati kao HTML, **ne slati**: dovoljno je videti ima li polje za decu i uzrast.

**Kako sačuvati:** ceo odgovor servera kroz naš `HttpFetcher`, bez sečenja; uz svaku stranicu adresa i datum. Za test se
posle pravi isečak, ali deo o deci ostaje doslovno. Ako je pravilo u PDF-u ili na slici, samo zabeležiti adresu i pitati vlasnika.

**Ishod po agenciji** je jedan od dva: doslovan citat sa adresom i datumom, ili "ne navodi" sa spiskom pregledanih stranica. Dok
postoji nepregledana stranica sa spiska, "ne navodi" se ne upisuje.

## 3. Kako adapter čita pravilo

1. Pravilo se čita **u svakom krugu**, sa iste stranice sa koje su i cene kad god je tamo. Broj iz pravila se ne piše u kod.
2. Ako je u opštim uslovima, ta stranica se čita jednom, na početku kruga. Pravilo na stranici objekta ima prednost nad opštim.
3. Ako je kod Sole Azura samo na stranici objekta, adapter više ne radi jedan zahtev nego po jedan za svaki objekat.
4. Rezultat čitanja su redovi: uzrast od i do, **iznos** ili **procenat od cene odraslog**, uslov (pomoćni ležaj, broj odraslih), doslovan tekst.
5. Procenat se računa kroz `Decimal` nad cenom odraslog iz iste ćelije, na dve decimale. "Popust 30%" znači da dete plaća 70%, a "deca plaćaju
   50%" znači 50%. Ako tekst ne kaže jasno šta od ta dva važi, cena se ne upisuje.
6. Nikad tiho:

| Slučaj | Šta se radi |
|---|---|
| Tekst pominje decu i ima cifru, a pravilo se ne razume | upozorenje sa tekstom, dete se računa kao odrasli |
| Pravilo je ranije nađeno, sada ga nema | upozorenje, stara dečja cena se ne prenosi |
| Stranica sa pravilom nije učitana | upozorenje, dete se računa kao odrasli; cene za odrasle ostaju |

**Čitanje uzrasta** (`parse_child_ages`, dopunjeno 20.12.2026) vraća sva pravila iz teksta, svako sa svojim delom teksta:

| Tekst | Ranije | Sada |
|---|---|---|
| `deca do 12 godina 50%` | 0 do 11 | isto |
| `deca od 2 do 12 godina` | 2 do **12** | 2 do 11, isto kao "do 12" |
| `Deca do navršenih 12 godina` | ništa | 0 do 11 |
| `Prvo dete 2.00-9.99` | ništa | 2 do 9 |
| `Dete na pomoćnom ležaju do 12 godina` | ništa | 0 do 11 |
| `Deca 0-2 besplatno, deca 2-12 50%` | samo 0 do 2 | 0 do 1 i 2 do 11 (od 22.12.2026) |
| `Beba besplatno, dete 2-11 199€` | samo 2 do 11 | 0 do 1 i 2 do 10 (od 22.12.2026) |

* Od 22.12.2026 i opseg sa crticom (`2-12`) znači "do 12", dakle najviše 11 (ADR 0006, tačka 32; `docs/recon/uzrast-deteta.md`). `11,99` je doslovno 11.
  Uz pravilo ide i napisana granica (`written_to`, u ceni `child_age_to_written`), pa izvor koji izričito piše da je 12 još dete (`source.child_age_upper = INCLUSIVE`)
  dobija 12; to odlučuje upis u API-ju, ne adapter.
* "Prvo" i "drugo dete" su dva pravila sa istim uzrastom; redni broj ostaje u tekstu, a adapter mora da ga pročita.
* Datum, procenat, cena i broj noći se ne čitaju kao uzrast.

Oblici su iz recon-a drugih agencija i pretpostavke. Pravi tekst Sole Azura i Oktopoda još nismo videli.

## 4. Kako se upisuje

Svaki red pravila daje jedan `PriceIn` **po sobi, terminu i prevozu**. Sa reda odraslog se prepisuju `room_code`, ležajevi,
`min_paying`, `pricing_basis`, usluga i valuta.

| Agencija piše | Upis |
|---|---|
| Iznos za uzrast | `CHILD`, `child_age_from` i `child_age_to`, iznos |
| Procenat | `CHILD`, izračunat iznos, doslovan tekst u `notes` |
| Besplatno na pomoćnom ležaju | `CHILD`, iznos 0 (baza to dozvoljava) |
| Besplatan smeštaj, plaća se prevoz | `CHILD` sa cenom prevoza, samo ako je agencija navodi; inače kao odrasli |
| Plaća kao odrasli | `CHILD` sa cenom odraslog |
| Beba bez ležaja | `INFANT`, sa uzrastom i iznosom |
| Druga cena za drugo dete, ili samo uz dvoje odraslih | skuplja varijanta, uz napomenu |
| Ništa | ništa; dete se računa kao odrasli, uz napomenu |

Oba uzrasta se uvek upisuju. Kad su prazna, solver uzima 0 do 11, što agencija možda nije rekla.

## 5. Šta solver radi sa tim

Soba `1/3+1`, odrasli 200, dete od 2 do 11 godina 100 evra. `childPricing` je `Solution.child_pricing`:

| Sastav | Ukupno | `childPricing` | Zašto |
|---|---|---|---|
| 3 odrasla, dete 5 god. | 700 | `PRICE_LIST` | dete je na pomoćnom ležaju, dečja cena važi |
| 2 odrasla, dete 5 god. | 600 | `AS_ADULT` | dete je na osnovnom ležaju i plaća kao odrasli |
| 2 odrasla, deca 5 i 7 god. | 700 | `AS_ADULT` | jedno dete 100, drugo 200 |
| 2 odrasla, dete 5 god., `min_paying=4` | 800 | `AS_ADULT` | još se doplaćuje četvrto mesto po ceni odraslog |

**Ispravljeno 20.12.2026 (zadatak 077):**

| Primer | Staro | Novo | Obrazloženje |
|---|---|---|---|
| `1/2+1`, odrasli 200, pomoćni ležaj 50, dete do 11 god. 150; 1 odrasli, deca 5 i 14 god. | 550 | **450** | Dete od 14 godina nema svoju cenu i na pomoćnom ležaju plaća 50. Solver ga je poredio po 200, pa je na pomoćni slao mlađe. Sada poredi ono što i naplaćuje |
| `1/3+1`, 3 odrasla i beba, `INFANT` 0 | 800 | **600** | cena za bebu se ranije nije čitala |
| `1/2`, 2 odrasla i beba, `INFANT` 0 | nema cene | **400** | beba ne zauzima ležaj |

* Beba bez ležaja ne popunjava ni plativo mesto (`min_paying`). Najviše jedna po sobi; druga se računa kao dete. Bez `INFANT` cene beba i dalje zauzima ležaj.
* `AS_ADULT` važi čim je bar jedno dete računato kao odrasli ili po ceni pomoćnog ležaja. Kad je dečja cena jednaka ceni odraslog, to je cena agencije.
* Cene bez dece se nisu promenile, pa indeks ne mora ponovo da se računa. Provereno na 4.000 nasumičnih cenovnika: sa decom je 91 cena niža, nijedna viša.
* Pretraga još ne prima decu, pa `childPricing` još nije u odgovoru API-ja.

**Ostaje:** ako agencija daje popust i na osnovnom ležaju, današnji model to ne može da zapiše; dete se tada računa kao odrasli, uz `AS_ADULT` (pitanje 3).

## 6. Pitanja za vlasnika, kad stignu stranice

1. **Otvoreno:** da li "do 12" i "od 2 do 12" uključuju dete od 12 godina? Do odluke ne uključuju, da ne obećamo nižu cenu.
2. Da li dete kod Oktopoda popunjava "plativo mesto"? Ako stranica ne kaže, ostaje skuplja varijanta.
3. Ako agencija daje popust i na osnovnom ležaju, da li da dodamo polje za to? Predlog: da, ali tek kad se takvo pravilo stvarno nađe.

## 7. Redosled

1. Domen i kontakt, pa preuzimanje stranica iz odeljka 2.
2. Nalaz po agenciji: citat ili "ne navodi", sa datumom.
3. Ispravke solvera iz odeljka 5: urađeno.
4. Adapteri, uz test čitanja uzrasta nad pravim tekstom.
5. Pretraga sa decom.
