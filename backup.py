"""Back up the accounts database (SQLite).

    python backup.py                 one copy now
    python backup.py --daily         one copy now, then every day
    python backup.py --restore FILE  replace the accounts with a copy (stop the site first)
"""
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

DATABASE = Path('/comptes/users.db')
FOLDER = Path('/sauvegardes')
KEEP = 14


def copy(source, target):
    """SQLite's own copy: correct even while the site is writing."""
    with closing(sqlite3.connect(f'file:{source}?mode=ro', uri=True)) as origin, \
            closing(sqlite3.connect(target)) as destination:
        origin.backup(destination)
        if destination.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError(f"{target} is damaged")


def backup():
    target = FOLDER / f'comptes-{datetime.now():%Y-%m-%d-%H%M%S}.db'
    partial = target.with_suffix('.partial')
    partial.unlink(missing_ok=True)
    copy(DATABASE, partial)
    partial.rename(target)
    for old in sorted(FOLDER.glob('comptes-*.db'))[:-KEEP]:
        old.unlink()
    print(f'Saved {target}', flush=True)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--restore']:
        copy(FOLDER / Path(sys.argv[2]).name, DATABASE)
        print('Accounts restored')
    elif sys.argv[1:] == ['--daily']:
        while True:
            try:
                backup()
            except Exception as error:  # try again tomorrow, but say so in the logs
                print(f'BACKUP FAILED: {error!r}', flush=True)
            time.sleep(24 * 3600)
    else:
        backup()
