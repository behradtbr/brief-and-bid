"""Consistent SQLite backup. Usage: python scripts/backup.py SOURCE DESTINATION."""
import os
from pathlib import Path
import sqlite3
import sys
source,target=map(Path,sys.argv[1:3])
if not source.is_file():raise SystemExit('Source database does not exist.')
if target.exists():raise SystemExit('Destination already exists; choose a new file.')
target.parent.mkdir(parents=True,exist_ok=True)
fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(fd)
with sqlite3.connect(source) as src,sqlite3.connect(target) as dst:
    src.backup(dst)
    result=dst.execute('PRAGMA integrity_check').fetchone()[0]
    if result!='ok':raise SystemExit('Backup integrity check failed: '+result)
print('Backup completed; SQLite integrity check: ok')
