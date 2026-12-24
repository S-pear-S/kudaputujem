# Postavljanje na server

Paket za bilo koji server sa Docker-om; hosting jos nije izabran. **Nista ovde nije objavljeno.** Zivo skrepovanje je i dalje
zabranjeno dok vlasnik ne potvrdi domen i kontakt mejl.

| Usluga | Sta je | Krece uz `up` | Ko je vidi |
|---|---|---|---|
| `db` | PostgreSQL 16 | da | samo `api` i `owner`; nema port ni izlaz na internet |
| `api` | API, pod korisnicima baze bez prava na semu | da | `127.0.0.1:8080` na serveru |
| `web` | sajt | da | `127.0.0.1:3000` na serveru |
| `owner` | migracije i komande vlasnika baze | ne, rucno | niko |
| `scraper` | jedan dnevni krug | ne, rucno | niko |

Fajlovi: `compose.server.yml`, `docker/server/`, `.dockerignore`. Razvojni `docker-compose.yml` sa ovim nema veze.

## 1. Vrednosti

Stoje u `/etc/kudaputujem/server.vars`, van repoa, vlasnik `root`, prava `600`. Bez neke od njih `docker compose` odbija da
krene i kaze koja nedostaje; isto proveravaju i same slike.

| Ime | Sta je |
|---|---|
| `DB_OWNER_PASSWORD`, `DB_API_PASSWORD`, `DB_INGEST_PASSWORD` | tri razlicite lozinke baze |
| `INGEST_API_KEY`, `ADMIN_API_KEY` | dva razlicita kljuca API-ja |
| `WEB_ORIGIN` | adresa sajta, npr. `https://primer.rs`, bez kose crte na kraju |
| `API_BASE_URL` | javna adresa API-ja, npr. `https://api.primer.rs`; mora da radi i iz pregledaca posetioca i sa servera |
| `SITE_URL` | isto sto i `WEB_ORIGIN`. **Prazno** dok sajt nije javan: tada odbija sve pretrazivace |
| `CONTACT_EMAIL` | kontakt na strani "O sajtu" i u User-Agent-u skrepera. Moze prazno: tada skreper odbija da radi |
| `SERVER_IPS` | javna adresa servera, vise njih odvojeno zarezom (odeljak 3) |
| `SENTRY_DSN` | nije obavezno |
| `API_PORT`, `WEB_PORT`, `PUBLIC_SUBNET` | nije obavezno, samo ako se podrazumevano (8080, 3000, `172.31.250.0/24`) sudara sa necim |

Svaka lozinka i kljuc se prave posebno, sa `openssl rand -hex 32`. Drugi znaci (`@`, `/`, `$`) bi pokvarili adresu baze.

## 2. Prvo pokretanje

Iz korena repoa na serveru:

```sh
dc() { docker compose -f compose.server.yml --env-file /etc/kudaputujem/server.vars "$@"; }

dc --profile owner --profile scraper build
dc up -d --wait db
dc run --rm owner                     # migracije, pod vlasnikom baze
dc exec db psql -h 127.0.0.1 -U kudaputujem kudaputujem
```

U `psql` se jednom zadaju lozinke, iste kao u `server.vars` (`\password` ih ne ostavlja u logu):

```
ALTER ROLE kudaputujem_api LOGIN;
\password kudaputujem_api
ALTER ROLE kudaputujem_ingest LOGIN;
\password kudaputujem_ingest
\q
```

Zatim:

```sh
dc up -d --wait                       # api i web; ceka da oba budu zdrava
dc ps
```

## 3. Proxy, HTTPS i adresa posetioca

Paket nema proxy, jer zavisi od hostinga (Caddy, nginx, tunel). Proxy radi na istom serveru, drzi HTTPS i:

* sajt salje na `127.0.0.1:3000`;
* API salje na `127.0.0.1:8080`, ali **samo putanje `/api/` i `/go/`**. `/internal`, `/admin` i `/health` ne idu na internet;
* pravu adresu posetioca **dopisuje na kraj** `X-Forwarded-For`, i za sajt i za API.

**`FORWARDED_ALLOW_IPS`** je spisak adresa kojima API veruje kad cita `X-Forwarded-For`. API ide kroz zaglavlje s desna i uzima prvu
adresu koja nije na spisku; po njoj broji zahteve. Compose ga sam sastavlja od dva dela:

* `PUBLIC_SUBNET`: nasa mreza. Zahtev proxy-ja stize sa njenog izlaza, a `web` je u njoj;
* `SERVER_IPS`: sajt zove API preko njegove javne adrese, pa proxy na kraj zaglavlja dopise adresu samog servera.

Ako `SERVER_IPS` nije tacan, svi posetioci preko sajta dele jedno ogranicenje i brzo dobiju 429. Ako je na spisku tudja adresa,
sa nje moze da se lazira posetilac. Zato slika odbija `*` i `/0`. Ako ispred servera stoji CDN, proxy mora prvo da iz njega izvuce
pravu adresu (podesavanje "real IP" za adrese tog CDN-a); CDN se ne dodaje ovde.

Ako se uvodi CDN, **`/api/search` ide mimo njegovog kesa**. Pretraga na koju odgovori CDN ne stize do API-ja, pa se ne broji u
`search_miss`. Kes u samom API-ju ne smeta, jer se broji i odgovor iz njega.

Provera posle postavljanja: sa dva razlicita prikljucka otvoriti sajt i pogledati da jedan ne trosi ogranicenje drugog.

## 4. Nova verzija

```sh
python scripts/backup.py dump "$(dc ps -q db)" /srv/kudaputujem/podaci/kopije     # docs/PODACI.md, docs/KOPIJA-BAZE.md
git pull
dc --profile owner --profile scraper build
dc run --rm owner                     # nove migracije, pre novog API-ja
dc up -d --wait
```

Migracije su jednosmerne: povratak na staru semu je samo vracanje kopije.

## 5. Skreper i komande vlasnika

`up` ne pokrece skreper, ni posle restarta servera. Jedan krug:

```sh
dc run --rm scraper daily
```

Dok domen nije potvrdjen, komanda staje pre ijednog zahteva i vraca gresku. Raspored je u `docs/RASPORED.md`: ovde bi `ExecStart` bio
gornja komanda umesto `.venv/bin/travelscrape`. Skreper deli mrezu sa `api`, jer kljuc bez HTTPS-a sme da ide samo na `localhost`. Zato se
`api` ne pravi iznova dok krug traje.

```sh
dc run --rm owner python -m travelapi.review
dc run --rm owner python -m travelapi.removal <izvor>
dc run --rm owner python -m travelapi.coverage
```

## 6. Provera i kvar

* `dc ps`: `healthy` za `api` znaci da vidi bazu (`GET /health`), a za `web` da odgovara. Docker sam ne pokrece ponovo uslugu koja je
  `unhealthy`, samo onu koja se ugasila; za uzbunu treba provera spolja, uz hosting.
* `dc logs --tail 100 api`: logovi se rotiraju, najvise 50 MB po usluzi.
* `dc down` gasi sve i cuva bazu. **`dc down -v` brise bazu.**

## 7. Sta je zakljucano

* Osnovne slike po digest-u, a paketi po verziji i hesu (`docker/server/*.lock`, `package-lock.json`). Posle promene zavisnosti:
  `sh docker/server/make-locks.sh`. Digest se menja rucno, bar jednom mesecno, zbog ispravki u samom sistemu slike.
* Nijedan proces nije root, sistem fajlova je samo za citanje, sve privilegije su oduzete.
* U sliku ulazi samo ono sto `.dockerignore` izricito dozvoljava. Tajne dolaze pri pokretanju i nisu ni u slici ni u istoriji slojeva.
* Slike se grade na serveru i ne salju ni na jedan registar.

## 8. Ostaje uz hosting

Proxy sa HTTPS-om, kopija baze van servera, provera spolja, raspored skrepera i `SENTRY_DSN`.
