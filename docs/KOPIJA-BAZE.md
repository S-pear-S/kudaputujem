# Kopija baze

Istorija cena ne može ponovo da se skrepuje. Ako se baza izgubi bez kopije, izgubljena je zauvek.

Skripta `scripts/backup.py` traži samo Python i Docker. Lozinka baze joj ne treba, jer radi unutar
kontejnera baze. Komande kreću iz korena repoa.

## Pravljenje kopije

```
python scripts/backup.py dump <kontejner> <folder> --keep-days 14
```

Nastaju dva fajla, koji uvek idu zajedno (vreme je UTC):

* `<baza>-2026-12-20-031500.dump`: cela baza, `pg_dump` u formatu custom;
* `<baza>-2026-12-20-031500.json`: broj redova po tabelama i heš kopije, za proveru.

Izlaz različit od 0 znači da nešto ne valja, i tada se **nijedna stara kopija ne briše**. To važi i
kad je neka tabela, koja je u prethodnoj kopiji imala redove, sada prazna: nova kopija se sačuva, ali
je možda kopija kvara. Uzrok treba naći istog dana, jer se sutra poredi sa ovom kopijom.

Folder za kopije je `kopije` u korenu za podatke: `podaci/kopije` na ovom računaru, `/srv/kudaputujem/podaci/kopije` na serveru
(`docs/PODACI.md`). Nije u gitu. Ranije kopije ostaju gde su.

## Probno vraćanje

```
python scripts/backup.py check <folder>/<kopija>.dump
```

Proverava heš, vraća kopiju u nov kontejner bez mreže, poredi broj redova za svaku tabelu i briše
kontejner. Prava baza se ne dira. Pokretati jednom nedeljno i pre svake migracije na serveru.

## Vraćanje posle kvara

Baza u koju se vraća mora da bude **nova i prazna**, sa istim imenom vlasnika i korisnicima
`kudaputujem_api` i `kudaputujem_ingest` (pravi ih `docker/api-user.sql`). API i skreper su za to vreme ugašeni. Na serveru:

```
docker exec -i <nov-kontejner> pg_restore --exit-on-error -U <vlasnik> -d <baza> < <kopija>.dump
```

Pokvarenu bazu ne brisati dok sajt ne proradi sa vraćenom.

## Na serveru

Još nije postavljeno, jer server ne postoji. Plan:

1. Svaki dan, pre kruga skrepovanja, `dump` u folder na serveru.
2. Odmah zatim oba fajla se šalju **van servera**. Kopija na istom serveru, ili na istom nalogu kod
   hostinga, ne spasava od kvara diska ni od gubitka naloga.
3. Jednom nedeljno `check` nad kopijom preuzetom sa tog drugog mesta, ne nad onom sa servera.
4. Kad `dump`, slanje ili `check` ne uspe, stiže uzbuna (isti kanal kao za izvore).

Kopija nema lozinke korisnika baze, ali ima sve ponude i cene, pa mesto ne sme da bude javno.

**[VLASNIK], odlučuje se uz hosting:**

| Pitanje | Predlog |
|---|---|
| Gde kopija ide van servera | prostor kod drugog ponuđača, sa nalogom koji sme da dodaje, a ne da briše |
| Koliko dana se čuva | 14 dana dnevnih; na drugom mestu i jedna mesečno, godinu dana |
