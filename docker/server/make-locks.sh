#!/bin/sh
# Pravi api.lock i scraper.lock: samo ono sto slici treba da radi, bez alata za testove. Verzije su iz
# requirements.in, pa u slici radi isto sto i u testovima. Pokrece se posle promene zavisnosti:
#   sh docker/server/make-locks.sh
# Da su spiskovi podskup requirements.lock proverava apps/api/tests/test_server_package.py.
set -e
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
root=$(pwd -W 2> /dev/null || pwd)
# travelcore nije na PyPI-ju, a u sliku se kopira kao izvorni kod.
echo "travelcore @ file:///${root#/}/packages/travelcore" > "$work/local.txt"
for name in api scraper; do
    case $name in api) project=apps/api ;; scraper) project=apps/scrapers ;; esac
    # uvloop se izostavlja: na Windows-u ga nema, pa testovi nikad nisu radili nad njim.
    uv pip compile "$project/pyproject.toml" -c requirements.in --overrides "$work/local.txt" \
        --generate-hashes --python-version 3.12 --python-platform linux \
        --no-emit-package travelcore --no-emit-package uvloop --no-header --no-annotate -q \
        -o "$work/$name.lock" > /dev/null
    { echo "# Pravi ga docker/server/make-locks.sh, ne menja se rucno."; cat "$work/$name.lock"; } \
        > "docker/server/$name.lock"
done
