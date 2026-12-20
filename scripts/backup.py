"""Dnevna kopija baze, i provera da se iz kopije baza zaista vraca.

    python scripts/backup.py dump <kontejner> <folder> [--keep-days 14]
    python scripts/backup.py check <kopija.dump>

`dump` pravi `<baza>-<datum>-<vreme>.dump` (pg_dump, format custom, vreme je UTC) i `.json` sa
brojem redova po tabelama i hesom. Oba nastaju iz istog snimka baze, pa upis u toku ne smeta.
`check` vraca kopiju u probni kontejner bez mreze, poredi broj redova i brise kontejner.

Izlaz razlicit od 0 znaci da kopija ne valja. Trazi samo Python i Docker; lozinka baze mu ne treba,
jer radi unutar kontejnera. Uputstvo: docs/KOPIJA-BAZE.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

IMAGE = "postgres:16-alpine"
_STAMP = "%Y-%m-%d-%H%M%S"

# Tacan broj redova za svaku tabelu, jednim upitom (pg_stat je samo procena).
_ROWS = r"""
SELECT format('%I.%I', n.nspname, c.relname) || E'\t' ||
       (xpath('/row/n/text()', query_to_xml(
           format('SELECT count(*) AS n FROM %I.%I', n.nspname, c.relname), false, true, '')))[1]
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind = 'r' AND n.nspname <> 'information_schema' AND n.nspname !~ '^pg_'
ORDER BY 1;
"""
_ROLES = "SELECT rolname FROM pg_roles WHERE rolname !~ '^pg_' ORDER BY 1;"
_PSQL = 'exec psql -XqAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
_DUMP = 'exec pg_dump -Fc --snapshot="$1" -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
_RESTORE = 'exec pg_restore --exit-on-error -U "$POSTGRES_USER" -d "$POSTGRES_DB"'


class BackupError(Exception):
    """Kopija nije napravljena ili ne valja."""


def _exec(container: str, script: str, *arguments: str) -> list[str]:
    return ["docker", "exec", "-i", container, "sh", "-c", script, "sh", *arguments]


def _run(command: list[str], what: str, **options: Any) -> str:
    options = {"stdout": subprocess.PIPE, **options}
    result = subprocess.run(command, stderr=subprocess.PIPE, check=False, **options)
    if result.returncode != 0:
        raise BackupError(f"{what}: {result.stderr.decode(errors='replace').strip()}")
    return (result.stdout or b"").decode()


def _query(container: str, query: str) -> list[str]:
    return _run(_exec(container, _PSQL), "upit nije uspeo", input=query.encode()).splitlines()


def _rows(lines: list[str]) -> dict[str, int]:
    return {table: int(count) for table, count in (line.split("\t") for line in lines)}


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _manifest(dump: Path) -> Path:
    return dump.with_suffix(".json")


def _copies(folder: Path, database: str) -> list[tuple[datetime, Path]]:
    """Zavrsene kopije ove baze, od najstarije. Drugi fajlovi u folderu se ne diraju."""
    name = re.compile(re.escape(database) + r"-(\d{4}-\d\d-\d\d-\d{6})\.dump")
    found = []
    for path in folder.iterdir():
        if (match := name.fullmatch(path.name)) and _manifest(path).is_file():
            found.append((datetime.strptime(match[1], _STAMP).replace(tzinfo=UTC), path))
    return sorted(found)


def dump(container: str, folder: Path, keep_days: int, now: datetime) -> Path:
    if keep_days < 1:
        raise BackupError("--keep-days mora biti bar 1")
    folder.mkdir(parents=True, exist_ok=True)
    owner, database = _query(container, "SELECT current_user; SELECT current_database();")
    earlier = _copies(folder, database)
    path = folder / f"{database}-{now.strftime(_STAMP)}.dump"
    if path.exists():
        raise BackupError(f"{path} vec postoji")
    partial = path.with_suffix(".partial")
    try:
        rows = _dump_to(container, partial)
        with partial.open("rb") as file:
            listing = _exec(container, "exec pg_restore --list")
            _run(listing, "kopija ne moze da se procita", stdin=file)
        if not sum(rows.values()):
            raise BackupError("baza nema nijedan red; kopija nije sacuvana")
        manifest = {
            "owner": owner,
            "roles": _query(container, _ROLES),
            "sha256": _sha256(partial),
            "rows": rows,
        }
        _manifest(path).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)

    if earlier:
        before = json.loads(_manifest(earlier[-1][1]).read_text(encoding="utf-8"))["rows"]
        emptied = [table for table, count in before.items() if count and not rows.get(table)]
        if emptied:
            # Nova kopija je mozda kopija kvara, pa stare ostaju.
            raise BackupError(
                f"{path.name} je sacuvana, ali su ostale bez redova: {', '.join(emptied)}."
                " Nijedna stara kopija nije obrisana."
            )
    for made, old in earlier:
        if made < now - timedelta(days=keep_days):
            old.unlink()
            _manifest(old).unlink()
    return path


def _dump_to(container: str, target: Path) -> dict[str, int]:
    """Jedna transakcija drzi snimak, pa pg_dump i brojanje vide iste redove."""
    with subprocess.Popen(
        _exec(container, _PSQL), stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as session:
        assert session.stdin is not None and session.stdout is not None
        session.stdin.write(
            b"BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SELECT pg_export_snapshot();\n"
        )
        session.stdin.flush()
        snapshot = session.stdout.readline().decode().strip()
        if not snapshot:
            raise BackupError("baza nije dala snimak")
        with target.open("wb") as file:
            _run(_exec(container, _DUMP, snapshot), "pg_dump nije uspeo", stdout=file)
        output, _ = session.communicate(_ROWS.encode())
        if session.returncode != 0:
            raise BackupError("brojanje redova nije uspelo")
    return _rows(output.decode().splitlines())


def check(path: Path) -> dict[str, int]:
    """Vraca kopiju u probni kontejner i vraca broj redova po tabelama."""
    try:
        manifest = json.loads(_manifest(path).read_text(encoding="utf-8"))
        if _sha256(path) != manifest["sha256"]:
            raise BackupError(f"{path.name} je ostecena: hes se ne slaze")
    except (OSError, ValueError) as exc:
        raise BackupError(f"kopija nije citljiva: {exc}") from exc

    container = f"kudaputujem-restore-{uuid.uuid4().hex[:12]}"
    settings = [f"POSTGRES_USER={manifest['owner']}", "POSTGRES_DB=restored"]
    settings += ["POSTGRES_HOST_AUTH_METHOD=trust"]  # kontejner nema mrezu
    settings += ["POSTGRES_INITDB_ARGS=--encoding=UTF8 --locale=C.UTF-8"]
    environment = [part for setting in settings for part in ("-e", setting)]
    start = ["docker", "run", "-d", "--rm", "--network=none", "--name", container]
    try:
        _run([*start, *environment, IMAGE], "probni kontejner nije pokrenut")
        _wait(container)
        for role in manifest["roles"]:
            if role != manifest["owner"]:
                _query(container, 'CREATE ROLE "{}";'.format(role.replace('"', '""')))
        with path.open("rb") as file:
            _run(_exec(container, _RESTORE), "vracanje nije uspelo", stdin=file)
        restored = _rows(_query(container, _ROWS))
    finally:
        # `-v` brise i volumen koji je napravljen samo za ovaj kontejner.
        subprocess.run(["docker", "rm", "-f", "-v", container], capture_output=True, check=False)

    expected = manifest["rows"]
    different = [
        f"{table}: {expected.get(table)} u bazi, {restored.get(table)} u kopiji"
        for table in sorted(expected.keys() | restored.keys())
        if expected.get(table) != restored.get(table)
    ]
    if different:
        raise BackupError("broj redova se ne slaze: " + "; ".join(different))
    return restored


def _wait(container: str) -> None:
    """Privremeni server tokom inicijalizacije slusa samo na socket-u, zato 127.0.0.1."""
    ready = _exec(container, 'exec pg_isready -h 127.0.0.1 -U "$POSTGRES_USER"')
    for _ in range(120):
        if subprocess.run(ready, capture_output=True, check=False).returncode == 0:
            return
        time.sleep(0.5)
    raise BackupError("probna baza nije proradila za 60 sekundi")


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Kopija baze i provera vracanja")
    commands = parser.add_subparsers(dest="command", required=True)
    dumping = commands.add_parser("dump", help="napravi kopiju")
    dumping.add_argument("container")
    dumping.add_argument("folder", type=Path)
    dumping.add_argument("--keep-days", type=int, default=14)
    checking = commands.add_parser("check", help="vrati kopiju u probni kontejner")
    checking.add_argument("path", type=Path)
    options = parser.parse_args(arguments)
    try:
        if options.command == "dump":
            path = dump(options.container, options.folder, options.keep_days, datetime.now(UTC))
            print(f"kopija: {path} ({path.stat().st_size} B)")
        else:
            rows = check(options.path)
            total = sum(rows.values())
            print(f"vracanje uspelo: {len(rows)} tabela, {total} redova, isto kao baza")
    except BackupError as exc:
        print(f"GRESKA: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
