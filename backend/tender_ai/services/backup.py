"""Copy the database before each update, and bring a copy back when needed.

Copies stay on the same disk. They protect against a bad update or a damaged
file, not against losing the computer.
"""

import argparse
import re
import shutil
import sqlite3
from contextlib import closing

from tender_ai.database import connection
from tender_ai.database.notices import rome_now
from tender_ai.services import runs

KEEP = 3
SPARE = 1_000_000_000
NAME = re.compile(r"tenders-\d{4}-\d{2}-\d{2}\.db")


def folder():
    return connection.DB_PATH.parent / "backups"


def backups():
    """List the automatic copies, newest first."""
    return sorted((file for file in folder().glob("*.db") if NAME.fullmatch(file.name)), reverse=True)


def _copy_to(target):
    """Write a complete copy under a temporary name first, so a half copy is never used."""
    size = connection.DB_PATH.stat().st_size
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < size + SPARE:
        raise OSError("Not enough free disk space for a backup.")
    part = target.with_suffix(".part")
    part.unlink(missing_ok=True)
    try:
        with closing(connection.connect()) as db:
            # Reading and writing by others can go on meanwhile.
            db.execute("VACUUM INTO ?", (str(part),))
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)


def make():
    """Make today's copy, unless there is one, and keep only the newest few."""
    if not connection.DB_PATH.exists():
        return None
    target = folder() / f"tenders-{rome_now()[:10]}.db"
    if target.exists():
        return None
    _copy_to(target)
    for old in backups()[KEEP:]:
        old.unlink()
    return target


def restore(name):
    """Replace the database content with a copy. The current content is saved first."""
    source = folder() / name
    if source.name != name or not source.is_file():
        raise ValueError(f"There is no backup named {name}.")
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as copy:
        try:
            healthy = copy.execute("PRAGMA quick_check").fetchone() == ("ok",)
            copy.execute("SELECT COUNT(*) FROM tenders")
        except sqlite3.DatabaseError:
            healthy = False
        if not healthy:
            raise ValueError(f"{name} is damaged, so nothing was changed.")
        previous = folder() / "before-restore.db"
        if name != previous.name and connection.DB_PATH.exists():
            _copy_to(previous)
        with closing(connection.connect()) as db:
            copy.backup(db)


def main():
    """Run this command with the options provided in the terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true", help="Show the saved copies")
    group.add_argument("--restore", metavar="NAME", help="Go back to a saved copy")
    args = parser.parse_args()
    if args.list:
        for file in sorted(folder().glob("*.db"), reverse=True):
            print(f"{file.name}  {file.stat().st_size / 1e6:,.0f} MB")
        return
    with runs.only_one(wait=3) as free:
        if not free:
            parser.exit(1, "An update is running. Try again when it has finished.\n")
        try:
            if args.restore:
                restore(args.restore)
                print(f"Restored {args.restore}. The previous content is in before-restore.db.")
            else:
                made = make()
                print(f"Saved {made}" if made else "Today's backup already exists.")
        except (OSError, ValueError, sqlite3.Error) as exc:
            parser.exit(1, f"{exc}\n")
