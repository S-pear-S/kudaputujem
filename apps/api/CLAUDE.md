# apps/api: pravila za API, bazu i cenu

<!-- Ucitava se pri radu u ovom folderu. BUDZET: ispod 60 linija. -->

1. `/internal/*` je snake_case, `/api/*` camelCase (ADR 0002); novac u JSON-u kao string.
2. `ORDER BY` i imena kolona samo preko enuma koji nosi SQL izraz; nepoznat parametar daje 422.
3. Sirov SQL kroz psycopg 3 sa vezanim parametrima; bukvalni `%` ne ide kroz SQLAlchemy (koristi
   sirov kursor, `apps/api/migrations/_raw_sql.py`); `%(x)s IS NULL` sa None trazi eksplicitan cast.
4. Enum vrednost se menja na dva mesta: `packages/travelcore/src/travelcore/enums.py` i
   CHECK u novoj migraciji.
5. `normalize()` i SQL `norm_text()` daju identican rezultat
   (`apps/scrapers/tests/test_sql_parity.py`).
6. Cena za pretragu dolazi iz `departure_price_index` koji puni solver pri upisu; ista cena se
   sortira i prikazuje. `departure.min_price` se ne koristi (C2).
7. Solver je namerno konzervativan (dete u osnovnom lezaju placa kao odrasli); rezultat je procena
   za poredjenje. Ocekivani brojevi u testovima solvera su specifikacija.
8. U testovima se novac poredi preko `str()`, jer `Decimal ==` ignorise skalu.
9. Tip strane biblioteke `Optional` se obradjuje granom, ne `assert` ni `type: ignore`.
10. Testovi nad bazom rade na `kudaputujem_test` (port 5433); izmisljeni podaci nikad u razvojnu bazu.
