"""Koji parovi smeštaja bi počeli da se spajaju zbog nove `accommodation_kind` (ZADATAK 127).

    python apps/scrapers/scripts/compare_accommodation_kinds.py                # imena iz fixture-a
    python apps/scrapers/scripts/compare_accommodation_kinds.py --names imena.txt

`imena.txt` ima u svakom redu `izvor|ime`, izvor je `soleazur` ili `oktopod`. Stara pravila oba
adaptera su prepisana ovde namerno: u kodu ih više nema. Baza i sajtovi se ne diraju. Izlazni kod
je 1 kad bar jedan par počinje da se spaja (pravilo 6 u `CLAUDE.md`).
"""

from __future__ import annotations

import argparse
import itertools
import re
import sys
from pathlib import Path

from travelcore.normalize.accommodation import accommodation_kind
from travelcore.normalize.text import canonical_accommodation_name

_FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def _old_oktopod(name: str) -> str:
    lowered = name.lower()
    if "vila" in lowered or "villa" in lowered:
        return "VILLA"
    if "apartman" in lowered or "studio" in lowered:
        return "APARTMENT"
    return "HOTEL" if "hotel" in lowered else "OTHER"


def _old_soleazur(name: str) -> str:
    lowered = name.lower()
    if "hotel" in lowered:
        return "HOTEL"
    if "vila" in lowered or "villa" in lowered:
        return "VILLA"
    if "mezoneta" in lowered or "apartman" in lowered or "studio" in lowered:
        return "APARTMENT"
    return "OTHER"


_OLD = {"soleazur": _old_soleazur, "oktopod": _old_oktopod}


def _fixture_names() -> list[tuple[str, str]]:
    prices = (_FIXTURES / "soleazur" / "display_prices.html").read_text(encoding="utf-8")
    hotel = (_FIXTURES / "oktopod" / "putovanje_vila_penny.html").read_text(encoding="utf-8")
    names = [("soleazur", name) for name in re.findall(r"<h6><a[^>]*>([^<]+)</a>", prices)]
    return names + [("oktopod", name) for name in re.findall(r"<title>([^<]+)</title>", hotel)[:1]]


def _names_from(path: Path) -> list[tuple[str, str]]:
    names = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            source, _, name = line.partition("|")
            if source.strip() not in _OLD or not name.strip():
                raise SystemExit(f"red nije `izvor|ime` sa poznatim izvorom: {line!r}")
            names.append((source.strip(), name.strip()))
    return names


def _compatible(one: str, other: str) -> bool:
    """Kao `_compatible` u `accommodation/resolver.py`, bez zvezdica."""
    return len({one, other} - {"OTHER"}) <= 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--names", type=Path, help="fajl sa redovima `izvor|ime`")
    path: Path | None = parser.parse_args().names
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    rows = [
        (name, _OLD[source](name), accommodation_kind(name).value)
        for source, name in (_names_from(path) if path else _fixture_names())
    ]
    for name, old, new in rows:
        if old != new:
            print(f"vrsta se menja: {name!r}: {old} -> {new}")
    started = 0
    for (name, old, new), (name2, old2, new2) in itertools.combinations(rows, 2):
        if canonical_accommodation_name(name) != canonical_accommodation_name(name2):
            continue
        before, after = _compatible(old, old2), _compatible(new, new2)
        if before != after:
            started += after
            change = "pocinje da se spaja" if after else "prestaje da se spaja"
            print(f"{change}: {name!r} / {name2!r}")
    changed = sum(old != new for _, old, new in rows)
    print(f"imena: {len(rows)}, menja vrstu: {changed}, pocinje da se spaja: {started}")
    return 1 if started else 0


if __name__ == "__main__":
    sys.exit(main())
