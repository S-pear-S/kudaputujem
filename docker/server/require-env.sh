#!/bin/sh
# Ulaz slika za API i web: bez obaveznih vrednosti proces ne krece, umesto da tiho radi sa razvojnim.
# REQUIRED_ENV: imena koja moraju da imaju vrednost. DECLARED_ENV: moraju da budu navedena, a smeju da
# budu prazna, jer je praznina svesna odluka. Vrednosti se ne ispisuju.
missing=""
for name in $REQUIRED_ENV; do
    eval "value=\${$name:-}"
    [ -n "$value" ] || missing="$missing $name"
done
for name in $DECLARED_ENV; do
    eval "declared=\${$name+da}"
    [ -n "$declared" ] || missing="$missing $name(sme i prazno)"
done
if [ -n "$missing" ]; then
    echo "Nije pokrenuto, nedostaje:$missing" >&2
    exit 1
fi
case ",${FORWARDED_ALLOW_IPS:-}," in
    *"*"* | *"/0,"*)
        echo "Nije pokrenuto: FORWARDED_ALLOW_IPS ne sme da veruje svima" >&2
        exit 1
        ;;
esac
exec "$@"
