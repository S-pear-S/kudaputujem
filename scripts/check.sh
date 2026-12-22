#!/bin/sh
# Puna provera pred spajanje: testovi, lint, tipovi, granice uvoza, izgradnja weba sa budzetom JS-a i
# bezbednosne provere. Pokrece se iz bilo kog mesta: sh scripts/check.sh
# Samo neki koraci: sh scripts/check.sh ruff_api tsc (imena su u STEPS).
#
# Koraci idu jedan po jedan: pytest i security.sh ne smeju da dele bazu i Docker sa drugim.
# Trazi pokrenutu test bazu (docker compose --profile test up -d postgres-test), Docker i slobodne
# portove 8099 i 3055 (dimni test).
# Ispis je OK ili PAO po koraku, uz kraj izlaza koraka koji je pao; izlazni kod je 1 ako ista padne.

STEPS="pytest api_types ruff_scrapers ruff_api mypy lint_imports vitest eslint tsc build budget smoke security"

cd "$(dirname "$0")/.." || exit 1
root=$(pwd)
if [ -d .venv/Scripts ]; then PATH="$root/.venv/Scripts:$PATH"; else PATH="$root/.venv/bin:$PATH"; fi
export PATH PYTHONUTF8=1
work=$(mktemp -d) || exit 1
trap 'rm -rf "$work"' EXIT

pytest_() { python -m pytest -q; }
# Preskocen test nista nije proverio, pa je u svom koraku PAO.
strict_pytest() {
    python -m pytest -q -rs "$@" > "$work/strict.out" 2>&1
    code=$?
    cat "$work/strict.out"
    [ $code = 0 ] && ! grep -qi skipped "$work/strict.out"
}
# Tipovi weba prema semi API-ja. Test je i u pytest koraku, ali tamo se preskace bez node-a ili
# `npm install`.
api_types() { strict_pytest apps/api/tests/test_web_types.py; }
# API (8099) i `next start` (3055) zajedno nad test bazom; trazi izgradnju iz koraka build.
smoke() { (export SMOKE_WEB=1 && strict_pytest apps/api/tests/test_smoke_web.py); }
ruff_scrapers() { (cd apps/scrapers && ruff check .); }
ruff_api() { (cd apps/api && ruff check migrations src/travelapi tests); }
# Bez citanja starog kesa: `from travelcore import safe_logging` zapisan dok modul nije postojao ostaje
# u kesu kao greska i posle dodavanja modula, jer se `travelcore/__init__.py` nije promenio (ZADATAK 105).
# Pun prolaz traje oko 25 s i usput osvezi kes.
mypy_() {
    python -m mypy --strict --no-incremental packages/travelcore/src/travelcore apps/scrapers/src/travelscrape \
        apps/api/migrations apps/api/src/travelapi apps/api/tests
}
lint_imports() { lint-imports; }
vitest() { (cd apps/web && npm test); }
eslint() { (cd apps/web && npm run lint); }
tsc() { (cd apps/web && npx tsc --noEmit); }
build() { (cd apps/web && npm run build); }
budget() { (cd apps/web && npm run budget); }
security() { sh scripts/security.sh; }

steps=${*:-$STEPS}
for name in $steps; do
    case " $STEPS " in
        *" $name "*) ;;
        *) echo "nepoznat korak: $name (koraci: $STEPS)"; exit 2 ;;
    esac
done

failed=0
for name in $steps; do
    run=$name
    case $name in pytest | mypy) run=${name}_ ;; esac
    # Budzet i dimni test rade nad izgradnjom, pa bez uspesne izgradnje nemaju sta da provere.
    if { [ "$name" = budget ] || [ "$name" = smoke ]; } && [ -f "$work/build.failed" ]; then
        failed=1
        echo "PAO  $name (izgradnja nije uspela)"
        continue
    fi
    if "$run" > "$work/$name.log" 2>&1; then
        echo "OK   $name"
    else
        failed=1
        touch "$work/$name.failed"
        echo "PAO  $name"
        tail -n 30 "$work/$name.log" | sed 's/^/     /'
    fi
done
exit $failed
