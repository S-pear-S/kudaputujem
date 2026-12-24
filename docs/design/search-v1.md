# Pretraga v1: `GET /api/search` u Pythonu

Status: predlog, čeka pregled. Prekretnica M1 (`docs/PLAN.md`).

## 1. Ulaz

| Parametar | Pravilo |
|---|---|
| `destinationId` ili `destinationSlug` | opciono, najviše jedan; uključuje sve podređene destinacije; nepoznata daje 404 |
| `accommodationId` | opciono, umesto mesta (oba daju 422); sve agencije i termini za taj smeštaj; spojen smeštaj daje rezultate onog u koji je spojen; nepoznat daje 404 |
| `dateFrom`, `dateTo` | opseg datuma **polaska**, oba opciona; prošli polasci nikad ne izlaze |
| `adults` | 1 do 8, podrazumevano 2 |
| `transportType`, `boardType` | opciono, vrednosti iz `travelcore.enums` |
| `priceMin`, `priceMax` | opciono, granice su uključene; **ukupna** cena za sve putnike u EUR, isti iznos po kom se sortira; druge valute po kursu iz indeksa |
| `nightsMin`, `nightsMax` | opciono, 1 do 365, granice su uključene |
| `sortBy`, `sortDir` | `PRICE` (podrazumevano), `DATE`, `NIGHTS`, `UPDATED`; `ASC`/`DESC` |
| `page`, `pageSize` | od 1; podrazumevano 20, najviše 100 |

`SortBy` je enum koji nosi SQL izraz, pa tekst iz zahteva nikad ne ulazi u `ORDER BY`. Neispravna
vrednost i **nepoznat parametar** daju 422. Zato `childAges` i `rooms` ne mogu tiho
da daju cenu za pogrešan sastav.

## 2. Izlaz

Omotač kao danas: `data`, `total`, `page`, `pageSize`, `totalPages`, `hasNext`. Novo je
`unpricedOffers`: broj ponuda koje odgovaraju filterima, ali nemaju cenu za traženi broj odraslih.
Uz filter cene je 0, jer se za njih ne zna da li su u rasponu.

Jedan red je jedna ponuda sa jednim terminom:

* `offerId`, `title`, `url`, `lastSeenAt` ("ažurirano")
* `agency` (ime, slug), `accommodation` (ime, zvezdice, može `null`), `destination` (može `null`)
* `departure`: datumi, noćenja, prevoz, usluga, mesto polaska
* `matchingDepartures`: koliko termina ponude odgovara upitu
* `price`: `totalAmount`, `perPersonAmount`, `currency`, `adults`, `rooms` (oznaka sobe i broj, na
  primer 2 × 1/2), `hasMandatorySurcharges`

Prikazan je najjeftiniji termin koji odgovara; kod sortiranja po datumu, najraniji (za `DESC`
najkasniji). Iznosi su u valuti agencije i idu kao string, jer novac ne sme kroz float.
`types.ts` danas očekuje broj, pa se menja kad se tipovi generišu iz OpenAPI.

Ponuda izlazi samo ako važi sve: `offer.is_active`, `source.is_enabled`, `agency.is_active`,
`departure.is_available`, i viđena je u poslednjih 96 sati (kao Kotlin).
Istekle i popunjene se od zadatka 054 prikazuju iza aktivnih: `funkcije-v1.md`, odeljak 1.1.

## 3. Cena

**Predlog: puniti postojeći `departure_price_index` pri upisu ponude.** Za svaki termin i svaki
broj odraslih od 1 do 8 poziva se `solver.minimum_for_adults`, u istoj transakciji kao upis.
Pretraga čita taj red i po njemu filtrira, sortira i prikazuje.

* Ista cena se sortira i prikazuje, pa C4 za odrasle ne postoji.
* Izmereno oko 1 ms po terminu za svih osam vrednosti (4 tipa sobe).
* Migracija ne treba. Stari redovi nestaju sa terminom (`ON DELETE CASCADE`).
* Ponude čiji se sadržaj nije promenio preskaču upis, pa treba jednokratno punjenje.

Solver tokom upita je odbačen: za sortiranje bi računao sve termine, ne stranicu.
`departure.min_price` se ne koristi, jer ignoriše osnovu obračuna (C2).

**RSD služi samo za poređenje valuta**, ne prikazuje se. Kursna lista je danas prazna. Predlog:
poslednji kurs iz baze, inače rezervni iz podešavanja uz upozorenje. Nepoznata valuta ne dobija red
u indeksu, umesto Kotlinovog kursa 1:1.

**Ograničenja i prikaz:**

* Cena je procena za poređenje. Tekst uz cenu: "Procena za N odraslih, konačnu cenu potvrđuje
  agencija."
* Cena sadrži obavezne doplate koje agencija navodi ([cena-sa-doplatama-v1.md](cena-sa-doplatama-v1.md)).
  Uz cenu piše i koja doplata nije uračunata, kad joj nedostaje iznos ili kurs. Razlaganje je samo u detaljima.
* Solver ne popunjava sobu delimično. Nad fixture-ima **jedan odrasli nema cenu ni u jednom
  terminu**, a dvoje nemaju cenu u Neos Marmarasu (samo 1/3+1, 1/4 i 1/4+1). Takve ponude broji
  `unpricedOffers`. Cena se ne izmišlja.
* Solver ne gleda `min_stay_nights` ni uslugu na pojedinačnoj ceni. Fixture-i to nemaju.

## 4. SQL skica

```sql
WITH RECURSIVE podstablo AS (
    SELECT id FROM destination WHERE id = :dest
    UNION
    SELECT d.id FROM destination d JOIN podstablo p ON d.parent_id = p.id
), izbor AS (
    SELECT DISTINCT ON (o.id) o.id, d.id AS departure_id, d.start_date, d.nights,
           i.total_rsd, i.total_amount, i.currency, i.plan, o.last_seen_at,
           count(*) OVER (PARTITION BY o.id) AS matching_departures
    FROM departure_price_index i
    JOIN departure d ON d.id = i.departure_id AND d.is_available
    JOIN offer o ON o.id = d.offer_id AND o.is_active
    JOIN source s ON s.id = o.source_id AND s.is_enabled
    JOIN agency a ON a.id = o.agency_id AND a.is_active
    WHERE i.pax = :adults
      AND o.last_seen_at >= now() - interval '96 hours'
      AND d.start_date >= GREATEST(:today, :date_from) AND d.start_date <= :date_to
      AND o.destination_id IN (SELECT id FROM podstablo)
    ORDER BY o.id, i.total_rsd, d.start_date, d.id
)
SELECT * FROM izbor ORDER BY <izraz iz enuma> NULLS LAST, id LIMIT :n OFFSET :m;
```

Opcioni uslovi se dodaju samo kad su zadati. `:today` je datum u Beogradu i zadaje ga pozivalac,
zbog testova. `total` se broji posebnim upitom, jer se prozorski zbir gubi na stranici iza kraja.

**Indeksi:** upit pokrivaju postojeći: primarni ključ `(departure_id, pax)`, `idx_departure_dates`,
`idx_offer_destination` i `idx_destination_parent`. Novi tek kad `EXPLAIN ANALYZE` nad realnim
obimom pokaže potrebu.

## 5. Test plan

Test baza, oba fixture-a kroz pravi ingest, `today` zadat u testu:

1. Cena u odgovoru jednaka je solveru za svaki termin i 1 do 8 odraslih; poređenje preko `str()`.
2. Ručno proveren broj: Vila Penny, 20.05.2027, 2 odrasla, 340.00 EUR; jedan odrasli nema cenu.
3. Cena po jedinici i noći (C2): 60 EUR, 7 noći, daje 420.00.
4. Isključen izvor, neaktivna ponuda, neaktivna agencija, stara ponuda i prošli termin ne izlaze.
5. Halkidiki vraća Hanioti i Neos Marmaras; Hanioti ne vraća Neos Marmaras.
6. Granice datuma, filteri, svako sortiranje, stabilan redosled, stranica iza kraja čuva `total`.
7. Nepoznat parametar, loš `sortBy` i `pageSize=101` daju 422.
8. Ponovljen ingest menja red u indeksu i ne ostavlja stare.

## 6. Šta se ne prenosi iz Kotlina

* Deca i broj soba: indeks ih ne nosi (C4), M2.
* `priceMax`, `starsMin`, noćenja, mesto polaska, zemlja, tip proizvoda: van v1.
* `PRICE_PER_PERSON`: za isti broj odraslih daje isti redosled kao `PRICE`. `STARS` i `RATING`:
  adapteri ne daju te podatke.
* Druga cena posle sortiranja (uzrok C4), tiha zamena lošeg `sortBy` i keš od 300 s (prvo merenje).

## 7. Otvoreno za pregled

1. **Sitonija u geo podacima nema podređenih mesta**, a Neos Marmaras stoji pod Halkidikijem.
   Pretraga "Sitonija" ga neće naći dok se hijerarhija ne ispravi novom migracijom.
2. **Izlaz M1 ("Sitonija, jul, 2 odrasla") nije ostvariv sa fixture-ima:** nema julskih termina ni
   cene za dvoje u Neos Marmarasu. Predlog: Hanioti, maj 2027, 2 odrasla.
3. Soleazur ponude imaju isti link na ceo cenovnik, ne na tačnu ponudu. Prihvatiti za v1?
4. Da li je rezervni kurs prihvatljiv dok NBS sinhronizacija ne postoji?
5. Deca i broj soba ostaju za M2.

## 8. Dopuna v1.1: način prevoza (`docs/decisions/0005`)

Nov parametar `transportMode`: `AGENCY` (podrazumevano) ili `OWN`. `transportType` ostaje dodatni
filter i gleda prevoz same ponude.

* **Bez prevoza** je termin čija je ponuda `ACCOMMODATION`, ili mu je prevoz `OWN` ili `NONE`.
* `AGENCY` vraća ponude sa prevozom agencije. Termin bez prevoza izlazi samo ako ista agencija za
  isti smeštaj i isti termin (isti prvi dan i broj noćenja) nema i ponudu sa svojim prevozom. Takav
  red nosi `transportIncluded: false` i `transportOptions`, spisak ponuda prevoza drugih agencija.
  Računa se samo ponuda sa prevozom koja i sama prolazi sve filtere zahteva (`boardType`,
  `transportType`, datumi, odredište) i ima cenu za traženi broj odraslih. Kad je filter isključi,
  verzija bez prevoza ostaje u rezultatu, inače bi smeštaj nestao bez zamene.
* `OWN` vraća samo ponude bez prevoza. Cena je bez prevoza, a `transportOptions` je prazan.
* Ponuda tipa `TRANSPORT` nikad nije sopstveni red. Izlazi samo kao opcija uz smeštaj.

**Pravilo poklapanja:** druga agencija, odredište prevoza je isto ili nadređeno odredištu smeštaja,
i polazak pada od dana pre početka (noćni polazak) do poslednjeg dana termina, a nije prošao. Iz
svake ponude uzima se prvi takav polazak.
Najviše 10 opcija, po datumu pa po ceni. Zbir se ne računa, jer se svaki deo kupuje posebno.

**Ograničenja:**

* Mesto polaska je slobodan tekst. Prikazuje se, ali se po njemu ne filtrira.
* Prevoz koji kreće dan ranije nudi se i kad nije noćni, jer podaci ne nose vreme polaska.
* Datum povratka se ne poredi sa krajem smeštaja. Polazak usred termina se takođe nudi. Zato red
  nosi oba datuma prevoza.
* Nadređeno odredište može biti i cela zemlja, pa prevoz "Grčka" izlazi uz svako mesto u Grčkoj.
* Cena prevoza ide kroz isti solver: sedište se upisuje sa kapacitetom 1. Solver dozvoljava
  najviše 6 jedinica, pa za 7 i 8 odraslih prevoz nema cenu (`price: null`).
* Nijedan adapter danas ne daje ponude tipa `TRANSPORT`, pa je spisak u praksi prazan.

Isti spisak nosi i svaki aktivan termin bez prevoza na stranici detalja (`GET /api/offers/{id}`,
zadatak 087). Tamo nema filtera zahteva, pa se ne sklanja ni termin bez prevoza kad ista agencija
ima i verziju sa prevozom: detalji prikazuju sve termine ponude.
