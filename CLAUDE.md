# CLAUDE.md: kudaputujem

<!-- BUDZET: ceo fajl ispod 120 linija, najvise 15 numerisanih pravila. Pravilo ulazi samo
     zamenom drugog (blok jezgra R02-2.8). Detalji: apps/scrapers/CLAUDE.md, apps/api/CLAUDE.md,
     istorija i poznati problemi: docs/ISTORIJA.md, plan: docs/PLAN.md, odluke: docs/decisions/. -->

## Orijentacija

- Metapretrazivac ponuda srpskih turistickih agencija: pretraga i poredjenje kod nas, kupovina
  dubinskim linkom kod agencije, kombinovanje agencija. Nema lead forme ni placanja; bez
  licnih podataka osim kolacica analitike uz pristanak (`docs/decisions/0004-proizvod-prikaz-i-link-ka-agenciji.md`,
  `docs/decisions/0005-prikaz-rezultata-i-prevoz.md`). Cilj: sto vise agencija, bez kontakta, legalno.
- Paketi: `packages/travelcore` (enumi, modeli, normalizacija), `apps/scrapers` (skreperi),
  `apps/api` (FastAPI, psycopg 3, alembic), `apps/web` (Next.js 15).
- Windows, `D:\Kiki\kudaputujem`, jedan `.venv` u korenu, Python 3.12.
- Baza za testove: `docker compose --profile test up -d postgres-test`, pa `pytest` (conftest bira
  test bazu). Razvojnu bazu i njen volumen ne dirati.
- Provere pre commita: `pytest`, `ruff check` (u apps/scrapers i apps/api), `mypy --strict` (poziv
  u docs/ISTORIJA.md, odeljak Komande), `lint-imports` (3 kept, 0 broken); za apps/web `npm test`.
  Posle promene zavisnosti i pre objave: `sh scripts/security.sh` (`docs/design/bezbednost-v1.md`).
- Rad ide kroz `.agent-posta/RAD.md` (ignorisan): planer zadaje, izvrsilac izvrsava, commit na
  `agent/rad`. Spajanje radi vlasnik.
- Odgovor vlasniku pocinje sa "Jevrem brat"; sto manje teksta, bez dijakritika; pitati sve sto nije jasno.
- Merene vrednosti (broj testova, linija, izvora) se ne pisu u ove fajlove, citaju se iz komande.

## Pravila

1. Nula traga alata u gitu i na GitHub-u: bez `Co-Authored-By`, "Generated with" i linkova na
   sesiju. Nikad `git push`. `.claude/` se ne commit-uje; ignorisanje ide u `.git/info/exclude`.
2. Izvor podataka je samo ono sto agencija javno prikazuje, uz `robots.txt` i uslove koriscenja.
   Nikad captcha, login, rotacija proxy-ja, laziran otisak browsera. Agencije se ne kontaktiraju.
   Devet blokiranih izvora i njihovi preprodavci su trajno van (spisak u apps/scrapers/CLAUDE.md).
3. Zivo skrepovanje pravih sajtova tek kad vlasnik potvrdi domen i kontakt za User-Agent.
4. Izvor se ne ukljucuje bez dozvole kao podatka u bazi (V5): verdikt uslova i robots sa datumom.
5. Pogresna ili tiho izgubljena cena je najgori kvar. Novac je `Decimal`, samo kroz
   `travelcore.normalize.money`; celija sa ciframa koja ne da cenu je upozorenje, ne tisina.
6. Pogresno spojen hotel je gori od duplikata: deduplikacija ne spaja ispod praga (PENDING).
7. Ispravka buga nosi test koji pada na starom kodu; pokazi pad u izvestaju. Kapija i test se
   dokazuju padom, ne postavljanjem.
8. Izvestaj nije dokaz: uz tvrdnju ide komanda i njen izlaz.
9. Jedan commit radi jednu stvar; usputne izmene alata se vracaju i rade posebno.
10. Kad nesto nije u opisu zadatka a trazi odluku, stani i pitaj (BLOKIRAN), ne pogadjaj.
11. Migracije su jednosmerne: primenjena se ne menja, pise se nova; nema rucnog `ALTER TABLE`.
12. `travelcore` zavisi samo od pydantic; smer zavisnosti cuva `lint-imports`.
13. Tajne nikad u repo; `.env` se ne cita.
14. Kod na engleskom, komentari i dokumentacija na srpskom.
15. Primi pa oznaci: sto ne staje u nas oblik menja nas model ili adapter, a izvor se zbog toga ne odbacuje (`docs/design/prijem-v1.md`).
