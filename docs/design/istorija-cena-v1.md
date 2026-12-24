# Istorija cena: beleženje

Status: urađeno 20.12.2026 (V23). Samo beleženje, bez prikaza posetiocu. Stavka S0 iz [analitika-v1.md](analitika-v1.md).

## Šta se beleži

Tabela `price_history`: jedan red je jedna cena jednog termina, od `valid_from` do `valid_to`. Prazan `valid_to` znači da cena i dalje važi.

| Događaj | Šta se upisuje |
|---|---|
| Nova cena | jedan red |
| Ista cena, pa i kad se promeni naslov ili napomena | ništa |
| Promenjena cena | stari red se zatvara, nov se otvara u istom trenutku |
| Nestane soba, termin ili cela ponuda | red se zatvara |
| Termin se vrati | nov red |
| Neuspeo krug ili pala stranica | ništa se ne zatvara |

* Upis je u istoj transakciji kao ponuda (`ingest/writer.py`), a za ponude koje krug nije video u transakciji kraja kruga (`crawl/service.py`).
* Iznos je u valuti agencije. Zapisani su i ležajevi, uzrast deteta i osnova obračuna, pa cena za bilo koji sastav može da se izračuna naknadno.
* Drugačije ime sobe je druga cena: kod Sole Azura dve sobe mogu imati istu oznaku.
* Cena pre popusta se ne beleži.
* Doplate su u `surcharge_history` (V32), po istom pravilu. Red pripada ponudi, a `departure_id` je popunjen samo kad doplata važi za jedan termin. Nov tekst agencije uz isti iznos ne pravi red; ako se više doplata razlikuje samo po tekstu, njihov broj je u `copies`.
* API može da doda red i da ga zatvori, ali ne može da ga obriše ni da mu promeni iznos.

**Za budući prikaz:**

* Dan bez uspešnog kruga se vidi iz `crawl_run`, ne iz ove tabele.
* Red nema oznaku da se promenio naš način čitanja, a ne cena (traži je analitika-v1, 3.6). Za sada se takva promena prepoznaje samo po datumu izmene adaptera. Oznaku treba dodati pre prikaza.

## Koliko raste

Izmereno na probnoj bazi: **oko 180 bajtova po redu**, sa indeksima. Beleženje za ponudu sa 32 termina i 128 cena traje 10 do 17 ms.

Broj cena po izvoru i udeo dnevnih promena su **pretpostavke**; pravi brojevi stižu sa prvim živim krugovima. Za 100 izvora i jedan krug dnevno:

| Slučaj | Cena po izvoru | Promeni se dnevno | Na početku | Raste dnevno | 1 GB posle |
|---|---|---|---|---|---|
| mali | 5.000 | 2% | 90 MB | 1,8 MB | oko 17 meseci |
| srednji | 20.000 | 2% | 360 MB | 7 MB | oko 3 meseca |
| veliki | 20.000 | 10% | 360 MB | 36 MB | oko 3 nedelje |

**Rok čuvanja:** ništa se ne briše dok tabela ne pređe 1 GB. Veličina:

```sql
SELECT pg_size_pretty(pg_total_relation_size('price_history'));
```

Predlog kad pređe: obrisati zatvorene redove termina koji su prošli pre više od godinu dana. U srednjem i velikom slučaju to neće biti dovoljno u prvoj godini, pa tada treba odlučiti o većoj granici. Brisanje radi vlasnik baze, ne API.
