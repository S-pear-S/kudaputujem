# Koliko pretraga dovede do klika ka agenciji

Status: predlog, čeka odluku vlasnika (odeljak 6). Nema koda ni migracije.

**Cilj:** po danu i mestu, koliko pretraga dovede do odlaska na sajt agencije. Bez kolačića i bez oznake posetioca u bazi, istim
mehanizmom kao `search_miss` (`click/seen.py`).

**Danas:** klik (`/go`) upisuje vreme, ponudu i termin u `offer_click`. Pretraga se upisuje samo kad nema rezultata, pa procenat ne može
da se izračuna. Klik ne zna odakle je došao: „Na sajt“ stoji i na strani ponude, na koju se stiže i sa Google-a.

## 1. Mogućnosti

* **M1, dva odvojena zbira.** Sve pretrage po danu i mestu, a pored njih klikovi iz `offer_click`. U količniku su i klikovi ljudi koji nisu pretraživali.
* **M2, spajanje u memoriji.** Pri pretrazi API pamti heš „adresa + mesto“, kao danas za praznu pretragu. Pri kliku proveri da li je ista
  adresa tog dana tražila mesto te ponude ili mesto iznad njega (Grčka za Paraliju). Ako jeste, raste zbir „pretrage sa klikom“.
* **M3, oznaka u linku.** Link iz rezultata nosi `?iz=pretraga`, a `/go` broji takve klikove. Oznaka mora da prođe i kroz stranu ponude i poređenje.

| | M1 | M2 | M3 |
|---|---|---|---|
| Odgovara na pitanje | samo grubo | **da** | delom: broji klikove, ne uspele pretrage |
| Može preko 100% | da | **ne** | da |
| Upisa dnevno, po posetiocu i mestu | 1 | 1, i još 1 ako klikne | 1, i još 1 po kliknutoj ponudi |
| Obrada adrese | heš pri svakoj pretrazi | isto, **i spajanje sa klikom** | heš pri svakoj pretrazi |
| Veličina (zadaci od oko 30 min, procena) | 2 | 3 | 4 |

**Preporuka: M2.** Jedina daje pravi procenat, a u bazi i dalje stoje samo zbirovi. Ako pravnik ne prihvati spajanje, ostaje M1: ista tabela bez druge kolone.

## 2. Šta se broji (M2)

* **Pretraga** je par posetilac i mesto u jednom danu, prva strana, sa rezultatom ili bez njega. Filter, sledeća strana i ponavljanje nisu nova pretraga. Pretraga bez mesta ide u red „bez mesta“.
* **Pretraga sa klikom** je takav par posle kog je ista adresa istog dana otvorila bar jednu ponudu tog mesta. Više klikova je i dalje jedan.
* **Dan je po Beogradu.** Klik posle ponoći ne spaja se sa pretragom pre ponoći.
* **Skup viđenih je odvojen od onog za `search_miss`.** U zajedničkom bi jedan brojač „potrošio“ posetioca drugom, pa bi drugi tiho stao.

## 3. Šta kvari broj

| Uzrok | Posledica | Šta radimo |
|---|---|---|
| Keš API-ja | nema je: broji se i odgovor iz keša, a grejanje keša ne ide kroz rutu | ništa |
| CDN ispred API-ja ili strane `/pretraga` | **pretraga na koju odgovori CDN se ne broji.** Web zove javnu adresu API-ja, a odgovor dozvoljava CDN keš. Pogađa i `search_miss` | kad se uvodi CDN, pretraga ide mimo njegovog keša |
| Roboti | **API ih u pretrazi danas ne prepoznaje**, jer web prosleđuje samo adresu, ne i `User-Agent`. Google bi bio posetilac bez klika. Pogađa i `search_miss` | web prosleđuje `User-Agent`, a važi isto pravilo kao za klik |
| Robot koji se predstavlja kao pregledač | ostaje, najviše jednom po adresi, mestu i danu | prihvata se |
| Više ljudi iza jedne adrese | broje se kao jedan, a tuđi klik može da potvrdi pretragu | prihvata se |
| Promena adrese (Wi-Fi, mobilni) | klik se ne spoji, procenat je manji | prihvata se |
| Restart API-ja | pretraga se broji ponovo, raniji klik se ne spaja | objava van špica |
| Više procesa API-ja | spajanje otkazuje nasumično | radi samo sa jednim procesom, kao danas |

Broj zato služi za poređenje mesta i nedelja, ne kao tačan procenat. Klik nije kupovina.

## 4. Baza

* **Tabela** (opis, ne migracija): dan, mesto ili „bez mesta“, broj pretraga, broj pretraga sa klikom. Jedan red po danu i mestu; drugi broj ne prelazi prvi.
* **Upisi:** primer, ne merenje posete: 1.000 posetilaca, po 2 mesta, klik u svakoj petoj pretrazi je 2.000 + 400 = 2.400 upisa dnevno.
* **Cena upisa**, izmereno 24.12.2026. na razvojnom računaru, Postgres u Docker-u: obično 4 ms. Kad 8 niti neprekidno upisuje isto mesto, prolazi oko 345 upisa u sekundi,
  a najsporijih 5% čeka 94 ms ili više. Primer od gore to ne dostiže. Upis produžava prvu pretragu mesta za tih nekoliko milisekundi; neuspeo ide u log i ne obara stranu.
* **Memorija:** skup od 100.000 heševa (postojeća granica `seen_max_keys`) je oko 9 MB, a trebaju dva. Preko granice se do kraja dana ne broji, uz upozorenje u logu.
* **Prava:** `kudaputujem_api` dobija `SELECT`, `INSERT` i `UPDATE` samo nad dve kolone sa brojevima, bez `DELETE`. `kudaputujem_ingest` ne dobija ništa. Preuzeta javna uloga
  može da pokvari zbir, ali iz tabele ne vidi ko je šta tražio.
* **Prikaz:** samo u našem izveštaju ([POKRIVENOST.md](../POKRIVENOST.md)). Ne utiče na redosled ponuda.

## 5. Politika privatnosti

Strane još nema (H3 u [funkcije-v1.md](funkcije-v1.md)). Činjenice za pravnika, ne tekst:

* Čuva se samo zbir po danu i mestu, bez adrese i bez kolačića.
* **Istog dana povezujemo pretragu i klik sa iste IP adrese.** U memoriji servera stoji heš sa slučajnom solju i ne upisuje se na disk. Dok so postoji, tretirati ga kao podatak o ličnosti.
* Heš se briše pri prvom sledećem brojanju narednog dana ili pri restartu, **ne tačno u ponoć**.
* `offer_click` od ranije čuva tačno vreme, ponudu i termin svakog klika. To nije dnevni zbir i navodi se posebno.
* Pravnik potvrđuje osnov obrade, da li treba pristanak i kako se ulaže prigovor.

## 6. Odluke za vlasnika

| # | Pitanje | Predlog |
|---|---|---|
| 1 | M1, M2 ili M3? | M2 |
| 2 | Po mestu ili jedan zbir za ceo sajt? | po mestu, ukupan se dobija sabiranjem |
| 3 | Kada? | pre objave, jer se propušteni dani ne nadoknađuju |
