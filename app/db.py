from contextlib import contextmanager
import sqlite3
import json
import hashlib
from pathlib import Path

SCHEMA = '''
CREATE TABLE IF NOT EXISTS schema_version(version INTEGER PRIMARY KEY);
INSERT OR IGNORE INTO schema_version VALUES(1);
CREATE TABLE IF NOT EXISTS jobs(
 id INTEGER PRIMARY KEY, title TEXT NOT NULL, text TEXT NOT NULL, platform TEXT NOT NULL,
 fingerprint TEXT NOT NULL UNIQUE, analysis TEXT, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS proposals(
 id INTEGER PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id),
 hook TEXT NOT NULL, solution TEXT NOT NULL, cta TEXT NOT NULL,
 settings TEXT NOT NULL, provenance TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','sent','responded','won')),
 parent_id INTEGER REFERENCES proposals(id),
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS patterns(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, niche TEXT NOT NULL, service TEXT NOT NULL,
 template TEXT NOT NULL, proposal_id INTEGER REFERENCES proposals(id),
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS proposals_job ON proposals(job_id);
CREATE INDEX IF NOT EXISTS patterns_metadata ON patterns(niche,service);
'''

class Database:
    def __init__(self, path: Path):
        self.path = path
        with self.connect() as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.path, timeout=5)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        try:
            with c:
                yield c
        finally:
            c.close()

    def one(self, sql, args=()):
        with self.connect() as c:
            row = c.execute(sql, args).fetchone()
            return decode(row) if row else None

    def all(self, sql, args=()):
        with self.connect() as c:
            return [decode(r) for r in c.execute(sql, args).fetchall()]

    def write(self, sql, args=()):
        with self.connect() as c:
            return c.execute(sql, args).lastrowid


def decode(row):
    data = dict(row)
    for key in ('analysis', 'settings', 'provenance'):
        if data.get(key):
            data[key] = json.loads(data[key])
    return data


def fingerprint(text):
    return hashlib.sha256(' '.join(text.casefold().split()).encode()).hexdigest()
