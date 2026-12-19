# Značenje kapacitetnih kolona

Status: prihvaćeno i urađeno 19.12.2026, sa `min_paying`. Odeljak "Danas" opisuje stanje pre izmene.

## Danas

| | Sole Azur, `1/3+1` | Oktopod, `1/3+1 STD` |
|---|---|---|
| Na sajtu piše | samo oznaka sobe | oznaka, pomoćnih ležaja 1, plativih osoba 4 |
| `capacity_adults` | 3, osnovni ležajevi | **4, plative osobe** |
| `capacity_extra` | 1 | **0** |
| `capacity_total` | 4 | 4 |
| `aux_beds` | nema | 1, ali završi samo u tekstu `notes` |
| Solver za troje u toj sobi | 3 x cena | ne dozvoljava |

**Solver** čita samo `capacity_adults` i `capacity_extra`. Manje gostiju od `capacity_adults` ne dozvoljava, osim jednog uz doplatu za
jednokrevetnu. `capacity_total` ne čita. Zato primer iz opisa `PriceIn` (apartman za 4, upisan samo `capacity_total=4`) daje dve jedinice, 120 umesto 60 evra.

## Predlog

| Kolona | Jedino značenje |
|---|---|
| `capacity_adults` | osnovni ležajevi |
| `capacity_extra` | pomoćni ležajevi; `aux_beds` ide ovde, bez posebne kolone |
| `capacity_total` | najviše osoba, uvek zbir prethodne dve |
| **`min_paying`** (nova, može biti prazna) | koliko osoba se najmanje naplaćuje kad soba nije puna |

**Oktopod** postaje 3, 1, 4 i `min_paying=4`. Sole Azur ostaje 3, 1, 4, bez `min_paying`.
**Solver:** posle raspoređivanja, ako je u sobi manje gostiju od `min_paying`, razlika se doplaćuje po ceni odraslog. Ostala pravila se ne menjaju.

**Zašto nova kolona, a ne samo ispravka ležajeva.** Provereno na sačuvanoj stranici Oktopoda (10 termina, 1 do 8 odraslih):

| Izmena | Cene za 3, 5, 6 i 7 odraslih | Ostale |
|---|---|---|
| Samo ležajevi 3 + 1 | **padaju u svih 10 termina**, npr. troje sa 435 na 390 evra | iste |
| Ležajevi 3 + 1 i `min_paying=4` | iste kao danas | iste |

Bez nove kolone bismo prikazali nižu cenu od one koju sajt možda naplaćuje. Da li troje zaista plaća četiri mesta, stranica ne kaže;
predlog uzima skuplju varijantu (pravilo 7 u `apps/api/CLAUDE.md`).

## Kad se podaci ne slažu

1. **Na istoj stranici:** izričita kolona ("pomoćnih ležaja") ima prednost nad oznakom sobe. Osnovni ležajevi se čitaju iz oznake.
   Ako je zbir i dalje sporan, uzima se **manji** kapacitet, uz upozorenje.
2. **Oznaka se ne razume:** red se preskače uz upozorenje. Danas Sole Azur tada tiho upisuje 2 ležaja.
3. **Dve agencije, isti hotel:** svaka ponuda zadržava svoj kapacitet. Ne prenosi se sa jedne na drugu.

## Šta se menja

| Mesto | Izmena |
|---|---|
| `travelcore/models.py` | polje `min_paying`; `capacity_total` različit od zbira je greška; ispravljen primer u opisu |
| Nova migracija | kolona `min_paying`; CHECK: zbir, `capacity_adults` bar 1, `capacity_extra` bar 0. Pre toga proveriti postojeće redove |
| `oktopod.py` | osnovni iz oznake, pomoćni iz kolone, plativi u `min_paying` |
| `soleazur.py` | nesigurna oznaka se preskače uz upozorenje |
| `occupancy.py`, `price_index.py`, `writer.py` | upis, čitanje i doplata za `min_paying` |
| `api-types.ts` | ponovo se generiše |

**Testovi:**
* `test_oktopod.py` i `test_oktopod_solver_integration.py` danas traže 4 i 0; menjaju se u 3, 1 i `min_paying=4`. Cena za četvoro ostaje 800.
* Očekivani brojevi u `test_occupancy.py` ostaju isti, jer je polje tamo prazno.
* Novo: troje u `1/3+1` plaća četiri mesta; apartman za 4 je jedna jedinica; neslaganje zbira se odbija.

Ponude Oktopoda se posle izmene jednom ponovo upisuju, jer im se menja `content_hash`. Ako se potvrdi da troje plaća tri mesta, dovoljno je da adapter
ne upiše `min_paying`.
