# Proba dnevnog kruga sa 100 izvora

Status: izmereno 24.12.2026. na razvojnom računaru, sa izmišljenim sajtovima i bez izlaza na internet. Kod nije menjan; ispravke iz odeljka 4 su predlozi.

**Zaključak.** Server od 2 vCPU i 4 GB nosi 100 izvora: krug, upis i pretraga ne staju. Prvo puca **vreme**, a ne server: izvori idu jedan za drugim, pa pun krug traje
oko 20 sati, a jedan spor sajt pomera sve posle sebe. Najjeftinija ispravka je pet sajtova u isto vreme, na istom serveru.

## 1. Kako je probano

* Baza: 35.000 ponuda, 420.000 termina i 2,9 miliona cena od 100 izvora. Uz njih još 100 probnih izvora sa po 12 strana, i posebno 11 izvora sa po 350.
* Tri dana kruga pravim kodom skrepera, API-ja i Oktopodovog adaptera. Drugog dana se deset izvora pokvari, a na zdravima 2% ponuda menja cenu i po jedna nestane.
* Pretraga mesta sa dva posetioca u isto vreme, bez keša odgovora. Kontejneri su ograničeni na 4 vCPU (baza 4 GB, API 1, skreper 1), pa na 2 vCPU (2,2, 0,5 i 0,5 GB).
* Razmak i rok su skraćeni (0,02 s i 1 s umesto 2 s i 30 s), pa je pravo trajanje **izračunato**, a ne izmereno.

## 2. Šta staje

| | 4 vCPU, 6 GB za tri kontejnera | 2 vCPU, 3,2 GB |
|---|---|---|
| Upis prvog dana, 1.200 novih ponuda | 169 s | 160 s |
| Upis narednog dana, bez loših izvora | 15 s | 16 s |
| Pretraga mesta u miru, p50 / p95 | 67 / 133 ms | 70 / 122 ms |
| Pretraga mesta dok traje prvi upis | 69 / 122 ms | 103 / 178 ms |
| Pretraga bez mesta, bez keša | 2,2 do 3,4 s | 2,5 do 2,6 s |
| Najviše memorije: skreper / API | 75 / 83 MB | 91 / 87 MB (350 strana po izvoru) |

* **Memorija skrepera ne raste sa brojem izvora**, jer se ponude šalju u serijama. Baza troši koliko joj se da: 1,1 GB svog keša, ostalo je keš diska.
* **Pravi krug, računski:** 35.000 strana po 2 s je 19,4 h. Upis dodaje oko 8 min, a prvog dana oko 75 min. Procesor skrepera radi oko 5 min ukupno, sve ostalo je čekanje na razmak.
* Trajanje dakle određuje samo broj strana puta razmak. Jači server ga ne skraćuje.

**Disk za 12 meseci, 100 izvora**

| Stavka | Veličina | Osnov |
|---|---|---|
| Baza na početku | 1,7 GB | izmereno |
| Istorija cena | 0,2 GB pa oko 4 MB dnevno, 1,7 GB godišnje | izmereno 184 bajta po redu; 2% promena je pretpostavka |
| Istekle ponude, koje se ne brišu | oko 1,7 GB | pretpostavka: godišnje se zameni ceo skup |
| Beleške o krugovima | manje od 0,1 GB | izmereno 80 kB po krugu |
| Sačuvan HTML, 60 dana | 4 GB | pretpostavka iz osvezavanje-v1, odeljak 7; još se ne čuva |
| Kopije baze, 14 dana | 1 do 3 GB | izmereno 79 MB po kopiji na početku; prave podatke sažima slabije |
| Sistem, slike kontejnera i dnevnici | oko 15 GB | procena |
| **Ukupno** | **oko 27 GB** | i najmanji disk iz ponude (75 GB) je dovoljan |

## 3. Loši izvori

Ponude 90 zdravih izvora su ostale: svakom je nestala samo ona jedna koje na sajtu više nema. Isto je i na manjem serveru.

| Drugog dana sajt | Ishod | Ponude | Uzbuna | Koliko zadrži ostale, pravo vreme |
|---|---|---|---|---|
| vraća 500 na sve | pao | ostaju | da | ništa |
| ne odgovara | pao | ostaju | da | 30 s |
| vraća 403 | pao, pauza jedan dan | ostaju | da | ništa |
| promeni HTML, cena nema | nepouzdan | ostaju | da | kao zdrav |
| vrati 40% ponuda | nepouzdan | ostaju | da | kraće |
| **vrati tačno pola** | **uredan** | **druga polovina se gasi** | da | kraće |
| cene puta tri | nepouzdan | stare cene ostaju | da | kao zdrav |
| 500 samo na stranama | pao posle 10 zaredom | ostaju | da | oko 1 min |
| strane ne odgovaraju | pao posle 10 zaredom | ostaju | da | oko 16 min |
| **jako spor, 27 s po strani** | **uredan** | tačne | **ne** | **oko 2,6 h** |

Trećeg dana su se svi osim onog u pauzi sami oporavili, i za svaki je stigla poruka "Ponovo radi".

**Nijedan nalaz ne kvari podatke zdravih izvora.** Izvor sa tačno pola ponuda je na samoj granici: pravilo hvata samo **manje** od pola. Uzbuna stiže, a ponude koje se vrate
na sajt vraćaju se u sledećem krugu.

## 4. Šta prvo puca i šta predlažem

| # | Šta | Ispravka | Veličina |
|---|---|---|---|
| 1 | Krug od 20 h. Preko oko 430 izvora po 100 strana, ili 123 po 350, ne staje ni u dan; svaki spor sajt smanjuje taj broj | 5 sajtova u isto vreme u istom procesu, uz isti razmak po sajtu: oko 4 do 5 h. Spor sajt tada zadrži samo jedan od pet redova | srednja |
| 2 | Spor sajt radi satima bez uzbune | najduže trajanje kruga po izvoru, npr. 3 h, pa prekid i uzbuna; bez gašenja ponuda. **Urađeno, zadatak 156** | mala |
| 3 | Kad `robots.txt` vrati 500 ili ne odgovori, uzbuna kaže "robots.txt zabranjuje ... Isključiti izvor ili kontaktirati agenciju". To nije tačno, a agencije se ne kontaktiraju | drugi tekst: "sajt ne odgovara", bez saveta da se izvor isključi. **Urađeno, zadatak 156** | mala |
| 4 | Tačno pola ponuda prolazi kao uredan krug | granica "pola ili manje". **Urađeno, zadatak 156** | jedan red i test |

Redosled: 3 i 4 odmah, 2 pre prvog pravog kruga, 1 kad bude oko 20 izvora. Broj 1 ne treba ranije: 22 izvora traju oko 4,5 h.

## 5. Koliki server za početak

**2 vCPU i 4 GB** je dovoljno za početak, a po ovoj probi i za 100 izvora. Cene su u [brzina-v1](brzina-v1.md), odeljak 8. Rezerve:

* procesor razvojnog računara je verovatno brži od iznajmljenog; merenje se ponavlja na pravom serveru pre širenja;
* web i proxy nisu bili u probi, a na 4 GB ostaje im oko 0,8 GB sa sistemom;
* pretraga bez mesta traje oko 2,5 s, pa bi na dva puta sporijem procesoru prišla roku od 5 s. Keš to ublažava, ali ne za pretrage sa filterima.

Kad memorije ponestane, prvi znak je sporija pretraga, ne pad. Tada se prelazi na 4 vCPU i 8 GB.
