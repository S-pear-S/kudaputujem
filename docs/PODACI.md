# Gde stoje podaci

Sve što nije u bazi ni u gitu ima jedan koren: promenljivu `DATA_DIR`. Bez nje važi:

* ovaj računar: `D:\Kiki\kudaputujem\podaci` (privremeno, dok nema servera);
* server: `/srv/kudaputujem/podaci`.

Foldere pravi, i ispisuje gde su, `python -m travelcore.storage`. Kod uzima putanju samo kroz `travelcore.storage.data_path`, koja
odbija ime koje bi izašlo iz foldera.

## Šta gde stoji

| Folder | Šta | Koliko raste | U kopiji |
|---|---|---|---|
| `strane/<izvor>/<datum>/` | strane agencija sačuvane za razvoj adaptera i proveru spora oko cene | oko 4 GB za 60 dana i 100 izvora, za 50 upola (pretpostavka, `design/sirenje-v1.md`) | ne; mogu ponovo da se preuzmu, a rok čuvanja je pitanje za pravnika |
| `slike/original` | slike kako su preuzete. **Još se ne preuzimaju** | od 0,6 GB (samo mesta) do 144 GB (svi smeštaji), računica u `design/slike-v1.md` | da, kad ih bude: skidanje traje danima |
| `slike/spremne` | umanjene slike za sajt | manje od originala | ne; prave se od originala |
| `kopije` | kopije baze (`scripts/backup.py`) | 1 do 3 GB za 14 dana (`design/sirenje-v1.md`) | ovo jeste kopija, i mora da ide **van servera** |
| `izvoz` | tabele izvezene za vlasnika | zanemarljivo | ne; prave se iz baze |
| `dnevnici` | dnevnici programa koji se pokreću ručno | zanemarljivo | ne |

Sama baza nije ovde: na ovom računaru je u Docker volumenu, i ne pomera se.

## Pravila

* Folder nije u gitu (`.gitignore`) i ne ulazi u Docker sliku (`.dockerignore` propušta samo nabrojano).
* Ništa odavde se ne služi javno. Jedini izuzetak će kasnije biti `slike/spremne`.
* Lozinke i ključevi ne idu ovde.

## Kopija baze

```
python scripts/backup.py dump kudaputujem-postgres podaci/kopije
```

Skripta i dalje traži folder kao argument, jer radi i bez instaliranog projekta. Kopije napravljene ranije u drugom folderu ostaju gde
su; skripta briše stare samo u folderu koji joj je zadat.

## Selidba na drugi disk ili server

1. Ugasiti ono što piše u folder: raspored kruga i kopija.
2. Prekopirati ceo folder. Windows: `robocopy D:\Kiki\kudaputujem\podaci E:\podaci /E`. Server: `rsync -a podaci/ server:/srv/kudaputujem/podaci/`.
3. Postaviti `DATA_DIR` na novu, punu putanju. Relativna se odbija.
4. Proveriti: `python -m travelcore.storage` ispisuje nove putanje, a `python scripts/backup.py check <kopija>.dump` prolazi nad poslednjom kopijom.
5. Tek tada obrisati stari folder.

Za bazu važi `docs/KOPIJA-BAZE.md`: seli se kopijom i vraćanjem, ne kopiranjem fajlova.
