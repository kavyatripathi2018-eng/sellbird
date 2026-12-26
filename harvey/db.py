"""SQLite storage. One file, a new connection per call, safe across threads."""

import json
import sqlite3
from contextlib import contextmanager

from harvey.paths import data_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS company (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL, website TEXT DEFAULT '', sender_name TEXT DEFAULT '',
    sender_role TEXT DEFAULT '', about TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE, description TEXT NOT NULL,
    pricing TEXT DEFAULT '', offer TEXT DEFAULT '', notes TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS prospects (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL, website TEXT DEFAULT '', industry TEXT DEFAULT '',
    employees INTEGER, location TEXT DEFAULT '',
    contact_name TEXT DEFAULT '', contact_role TEXT DEFAULT '', contact_email TEXT DEFAULT '',
    source TEXT DEFAULT 'manual', opted_out INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (name, website)
);
CREATE TABLE IF NOT EXISTS pages (
    id INTEGER PRIMARY KEY,
    prospect_id INTEGER NOT NULL REFERENCES prospects(id) ON DELETE CASCADE,
    url TEXT NOT NULL, title TEXT DEFAULT '', text TEXT NOT NULL, html TEXT DEFAULT '',
    fetched_with TEXT DEFAULT 'sample', fetched_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (prospect_id, url)
);
-- One row per generated thing. The newest row for a key is the current one.
CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    prospect_id INTEGER REFERENCES prospects(id) ON DELETE CASCADE,
    data TEXT NOT NULL,
    inference_id INTEGER,
    edited INTEGER DEFAULT 0,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS results_key ON results (kind, product_id, prospect_id, id);
CREATE TABLE IF NOT EXISTS replies (
    id INTEGER PRIMARY KEY,
    product_id INTEGER REFERENCES products(id) ON DELETE CASCADE,
    prospect_id INTEGER REFERENCES prospects(id) ON DELETE CASCADE,
    sender TEXT DEFAULT '', body TEXT NOT NULL, expected TEXT DEFAULT '',
    source TEXT DEFAULT 'manual', result TEXT, inference_id INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL, args TEXT NOT NULL, label TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued', error TEXT DEFAULT '',
    created_at TEXT DEFAULT CURRENT_TIMESTAMP, started_at TEXT, finished_at TEXT
);
CREATE TABLE IF NOT EXISTS inferences (
    id INTEGER PRIMARY KEY,
    task TEXT NOT NULL, model TEXT NOT NULL, endpoint TEXT NOT NULL,
    status TEXT NOT NULL, error TEXT DEFAULT '',
    prompt TEXT, response TEXT,
    prompt_tokens INTEGER, output_tokens INTEGER, seconds REAL, tokens_per_second REAL,
    offline INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


@contextmanager
def connect():
    con = sqlite3.connect(data_dir() / "harvey.db", timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def init() -> None:
    with connect() as con:
        con.execute("PRAGMA journal_mode = WAL")
        con.executescript(SCHEMA)


def rows(sql: str, *params) -> list[dict]:
    with connect() as con:
        return [dict(r) for r in con.execute(sql, params)]


def row(sql: str, *params) -> dict | None:
    found = rows(sql, *params)
    return found[0] if found else None


def run(sql: str, *params) -> int:
    """Execute one statement and return the new row id."""
    with connect() as con:
        return con.execute(sql, params).lastrowid


def insert(table: str, **values) -> int:
    cols = ", ".join(values)
    marks = ", ".join("?" for _ in values)
    return run(f"INSERT INTO {table} ({cols}) VALUES ({marks})", *values.values())


def save_result(kind, data, product_id=None, prospect_id=None, inference_id=None,
                edited=False) -> int:
    return insert("results", kind=kind, product_id=product_id, prospect_id=prospect_id,
                  data=json.dumps(data, ensure_ascii=False), inference_id=inference_id,
                  edited=int(edited))


def get_result(kind, product_id=None, prospect_id=None) -> dict | None:
    """The newest result: its data, plus a `_meta` entry saying where it came from."""
    r = row("SELECT r.*, i.model, i.seconds FROM results r "
            "LEFT JOIN inferences i ON i.id = r.inference_id "
            "WHERE r.kind = ? AND r.product_id IS ? AND r.prospect_id IS ? "
            "ORDER BY r.id DESC LIMIT 1", kind, product_id, prospect_id)
    if not r:
        return None
    data = json.loads(r["data"])
    data["_meta"] = {"inference_id": r["inference_id"], "model": r["model"],
                     "seconds": r["seconds"], "edited": bool(r["edited"]),
                     "created_at": r["created_at"]}
    return data


def get_setting(key: str, default: str = "") -> str:
    r = row("SELECT value FROM settings WHERE key = ?", key)
    return r["value"] if r else default


def set_setting(key: str, value: str) -> None:
    run("INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value", key, value)
