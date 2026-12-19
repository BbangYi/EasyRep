"""Create a verified online SQLite backup without stopping the API server."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3

if __package__:
    from .private_file import private_output
else:  # Direct execution of python ops/backup_database.py
    from private_file import private_output


BACKUP_FORMAT = "habitatos-%Y%m%dT%H%M%S%fZ.sqlite3"
BACKUP_NAME = re.compile(r"habitatos-[0-9]{8}T[0-9]{12}Z\.sqlite3")


def backup(database: Path, directory: Path, keep_days: int):
    if keep_days < 1:
        raise ValueError("--keep-days must be positive")
    if not database.is_file() or database.stat().st_size == 0:
        raise ValueError("Source database is missing or empty")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    output = directory / now.strftime(BACKUP_FORMAT)
    with private_output(output) as partial:
        uri = database.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as live, closing(sqlite3.connect(partial)) as copy:
            live.backup(copy)
            # The backup must restore from the main file without a separate WAL.
            copy.execute("PRAGMA journal_mode=DELETE")
            if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise sqlite3.DatabaseError("Backup integrity check failed")

    cutoff = now.timestamp() - keep_days * 86400
    for old in directory.iterdir():
        if old == output or not BACKUP_NAME.fullmatch(old.name):
            continue
        try:
            datetime.strptime(old.name, BACKUP_FORMAT)
        except ValueError:
            continue
        if (not old.is_symlink() and old.is_file()
                and old.stat().st_mtime < cutoff and not old.samefile(database)):
            old.unlink()
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--keep-days", type=int, default=30, help="Retention in days (default 30)")
    args = parser.parse_args()
    try:
        print(backup(args.database, args.directory, args.keep_days))
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"Backup error: {error}\n")


if __name__ == "__main__":
    main()
