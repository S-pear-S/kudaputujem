# Dnevni krug i raspored

**Još ne radi nad pravim sajtovima.** Živo skrepovanje je zabranjeno dok vlasnik ne potvrdi domen i
kontakt mejl. Do tada se komanda zaustavlja pre ijednog zahteva, kaže zašto i vraća izlaz 1.

## Komanda

```
travelscrape daily
```

1. Uzima od API-ja spisak uključenih izvora. Prvi je onaj koji je najduže bez dobrog kruga.
2. Obilazi ih jedan za drugim. Izvor koji padne ne zaustavlja ostale. Razmak po domenu (2 sekunde, ili
   `Crawl-delay` ako je veći) važi i između dva izvora na istom sajtu. Izvor koji je pauziran, jer nas je
   sajt odbio, preskače (`docs/design/osvezavanje-v1.md`, odeljak 5.1). Krug duži od `source.max_run_minutes`
   (podrazumevano 180) se prekida: ništa se ne upisuje i ne gasi, stiže uzbuna, a red ide na sledeći izvor.
   Rok se sam produžava na dva puta strane iz poslednjeg dobrog kruga puta razmak, kad je to više.
3. Čeka da API zagreje keš najčešćih pretraga nad novim podacima, najviše 30 minuta.
4. Traži od API-ja da pošalje uzbune i dnevni zbir stanja svih izvora. Samo uzbune šalje i
   `python -m travelapi.crawl.health --notify`.

Na kraju ispisuje po red za svaki krug, keš i stanje svakog izvora. **Izlaz je 0 samo kad je sve u
redu**; 1 znači da je neki krug pao, da izvor nije zdrav, da keš nije zagrejan ili da nijedan izvor nije
uključen.

Dva dnevna kruga ne mogu uporedo na istom računaru. Ako proces padne ili se server ugasi, sledeći krug
zatvara započeti kao neuspeo i kreće od početka; nijedna ponuda se zbog toga ne gasi.

## Podešavanja

Stoje u `/etc/kudaputujem/scraper.env`, van repoa:

| Ime | Šta je |
|---|---|
| `SCRAPER_API_URL` | adresa API-ja sa servera |
| `SCRAPER_INGEST_API_KEY` | isti ključ kao `INGEST_API_KEY` u API-ju |
| `SCRAPER_CONTACT_EMAIL` | adresa koju agencija vidi u User-Agent-u |

`SCRAPER_ADMIN_API_KEY` (isti kao `ADMIN_API_KEY` u API-ju) ne ide u ovaj fajl. Treba samo za ručno `travelscrape run --force`,
pa se zadaje u ljusci operatera za tu jednu komandu (bezbednost-v2 B2).

API mora da radi pre kruga. Ako se tek pokreće, komanda čeka oko 15 sekundi.

## systemd (predlog)

Primeri pretpostavljaju da je projekat u `/opt/kudaputujem` i da postoji korisnik `kudaputujem`.

```
sudo cp deploy/kudaputujem-daily.service deploy/kudaputujem-daily.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now kudaputujem-daily.timer
systemctl list-timers kudaputujem-daily.timer    # kad je sledeći
journalctl -u kudaputujem-daily.service          # šta je bilo
sudo systemctl start kudaputujem-daily.service   # odmah, van rasporeda
```

Kreće između 01:15 i 01:30 po beogradskom vremenu, i leti i zimi. Ako je server tada bio ugašen, krug
kreće čim se upali, pa može da padne i danju.

## cron

`deploy/kudaputujem-daily.cron` je za server bez systemd. Slabiji je: propušten krug se ne nadoknađuje,
vreme je po satu servera, a neuspeh se vidi samo u logu.

## Šta raspored ne rešava

* **Ako dnevni krug uopšte ne krene**, ili API ne radi, niko ne šalje uzbunu. Za to treba provera spolja,
  uz hosting (`docs/design/osvezavanje-v1.md`, odeljak 5.1).
* Uzbune za sada idu samo u log API-ja.
* Izvori idu jedan za drugim. To je dovoljno za nekoliko izvora; kad noć postane kratka, treba više
  radnika (isti dokument, odeljak 3.3).
* `crawl_delay_ms` i `schedule_cron` iz baze se i dalje ne čitaju.
