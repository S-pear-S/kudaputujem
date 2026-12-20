#!/bin/sh
# Bezbednosne provere: tajne u celoj istoriji, poznate ranjivosti u zavisnostima, nesigurni
# obrasci u kodu i licence. Pokrece se iz korena repoa, pre svake objave i posle svake promene
# zavisnosti: sh scripts/security.sh
#
# Trazi gitleaks, osv-scanner, uv i pokrenut Docker. Ako nekog alata nema, provera pada.
# Napolje idu samo imena i verzije paketa (osv.dev).

BANDIT=bandit==1.8.6
SEMGREP=semgrep/semgrep@sha256:4372a1de903521f9f10f877b6caf15d150d17e1ca592582682c8d02b77cbd4f6

cd "$(dirname "$0")/.." || exit 1
python=.venv/Scripts/python.exe
[ -x "$python" ] || python=.venv/bin/python
export PYTHONUTF8=1
work=$(mktemp -d) || exit 1
trap 'rm -rf "$work"' EXIT
mkdir "$work/src"
# Alati vide samo ono sto je u gitu ili ce uci, bez `.env` fajlova.
git ls-files -co --exclude-standard -z -- apps packages scripts ':!:*.env*' |
    tar --null -T - -cf - | tar -xf - -C "$work/src" || exit 1

check() {
    name=$1
    shift
    { "$@" > "$work/$name.log" 2>&1; echo $? > "$work/$name.code"; } &
}

secrets() { gitleaks git --log-opts=--all --redact --no-banner .; }
# `osv-scanner -r .` cutke preskace requirements.lock, jer ne poznaje to ime. Zato je format zadat.
vulnerabilities() {
    osv-scanner scan source -L requirements.txt:requirements.lock -L apps/web/package-lock.json
}
python_code() { (cd "$work/src" && uvx "$BANDIT" -r . -x '*/tests/*' -ll -ii -q); }
all_code() {
    # MSYS menja putanje u argumentima, pa se iskljucuje samo za Docker.
    source=$(cd "$work/src" && { pwd -W 2> /dev/null || pwd; })
    MSYS_NO_PATHCONV=1 docker run --rm -v "$source:/src:ro" "$SEMGREP" \
        semgrep scan --error --metrics=off --disable-version-check \
        --config p/python --config p/typescript --config p/react --config p/nextjs \
        --config p/owasp-top-ten --config p/sql-injection --config p/secrets \
        --severity WARNING --severity ERROR /src
}
licenses() { "$python" scripts/licenses.py; }

check secrets secrets
check vulnerabilities vulnerabilities
check python_code python_code
check all_code all_code
check licenses licenses
wait

failed=0
for name in secrets vulnerabilities python_code all_code licenses; do
    if [ "$(cat "$work/$name.code")" = 0 ]; then
        echo "OK   $name"
    else
        failed=1
        echo "PAD  $name"
        cat "$work/$name.log"
    fi
done
exit $failed
