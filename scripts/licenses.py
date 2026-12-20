"""Pada ako neka zavisnost ima GPL ili AGPL licencu. Za nju je potrebna odluka vlasnika.

LGPL i MPL su dozvoljeni: biblioteku koristimo neizmenjenu, na svom serveru. Cita instalirane
Python pakete i `package-lock.json`, pa mu mreza ne treba.
"""

from __future__ import annotations

import json
import re
import sys
from importlib.metadata import distributions
from pathlib import Path

_LOCK = Path(__file__).resolve().parents[1] / "apps" / "web" / "package-lock.json"
_FORBIDDEN = re.compile(
    r"(?<!L)A?GPL|(?<!Lesser )General Public License|Affero|SSPL|BUSL", re.IGNORECASE
)
# "LGPL" je izuzet iznad, a ovo su ista licenca, pisana recima.
_LESSER = re.compile(r"(GNU )?(Library or )?Lesser General Public License( v\d)?", re.IGNORECASE)


def is_forbidden(license_text: str) -> bool:
    return _FORBIDDEN.search(_LESSER.sub("LGPL", license_text)) is not None


def python_licenses() -> dict[str, str]:
    found = {}
    for package in distributions():
        meta = package.metadata
        classifiers = [c for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
        # `License` ume da nosi ceo tekst licence, pa se gleda samo prvi red.
        first_line = (meta.get("License") or "").strip().partition("\n")[0]
        text = meta.get("License-Expression") or "; ".join(classifiers) or first_line
        found[f"{meta['Name']} (Python)"] = text
    return found


def web_licenses() -> dict[str, str]:
    packages = json.loads(_LOCK.read_text(encoding="utf-8"))["packages"]
    return {
        f"{path.rpartition('node_modules/')[2]} (web)": str(package.get("license", ""))
        for path, package in packages.items()
        if path
    }


def main() -> int:
    ours = ("travelapi", "travelcore", "travelscrape")
    licenses = {
        name: text
        for name, text in {**python_licenses(), **web_licenses()}.items()
        if not name.startswith(ours)
    }
    unknown = sorted(name for name, text in licenses.items() if not text.strip())
    forbidden = sorted(f"{name}: {text}" for name, text in licenses.items() if is_forbidden(text))
    print(f"Licence: paketa {len(licenses)}, zabranjenih {len(forbidden)}, bez podatka {unknown}")
    for line in forbidden:
        print(f"  {line}")
    return 1 if forbidden else 0


if __name__ == "__main__":
    sys.exit(main())
