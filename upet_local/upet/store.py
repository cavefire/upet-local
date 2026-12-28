"""SQLite storage: boxes, cats and events."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .events import IS_VISIT

SCHEMA_VERSION = 1   # raise it when the tables change, and convert older files in Store()
SCHEMA = f"""
PRAGMA user_version={SCHEMA_VERSION};
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS boxes (
  sn TEXT PRIMARY KEY, im_id INTEGER UNIQUE NOT NULL, name TEXT NOT NULL,
  token TEXT NOT NULL, owner_id INTEGER, version TEXT DEFAULT '',
  last_seen REAL DEFAULT 0, bin_reset_at INTEGER NOT NULL, config TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cats (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, weight REAL NOT NULL,
  color INTEGER NOT NULL, follow INTEGER NOT NULL DEFAULT 0,
  birthday TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, sn TEXT NOT NULL, ts INTEGER NOT NULL,
  type INTEGER NOT NULL, event_type INTEGER NOT NULL, cat_id INTEGER NOT NULL,
  duration INTEGER NOT NULL, weight REAL NOT NULL,
  UNIQUE (sn, ts, type, event_type));
CREATE TABLE IF NOT EXISTS photos (cat_id INTEGER PRIMARY KEY, type TEXT NOT NULL, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS months (   -- totals from the official cloud, which keeps single visits only for a while
  cat_id INTEGER NOT NULL, month TEXT NOT NULL, visits INTEGER NOT NULL,
  weight REAL NOT NULL, duration REAL NOT NULL, as_of INTEGER NOT NULL, PRIMARY KEY (cat_id, month));
CREATE INDEX IF NOT EXISTS events_ts ON events (ts);
DELETE FROM kv WHERE k IN ('ha_mqtt', 'ha_devices', 'ha_id');   -- from versions before 1.0, with a password
"""

DEFAULT_CONFIG = {
    "auto_clean": True, "clean_delay_min": 10, "child_lock": False, "shake_mode": False,
    "bin_capacity": 30, "schedule": [],
    "quiet": {"on": False, "start": "22:00", "end": "07:00"},
    "light_off": {"on": False, "start": "22:00", "end": "07:00"},
}
MAX_CATS = 10   # keeps the box's download under its size limit
COLORS = 8


class Store:
    def __init__(self, path: Path | str):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.in_transaction = False
        self.db.executescript("PRAGMA journal_mode=WAL;" + SCHEMA)

    def save_copy(self, target: Path) -> None:
        """Writes a complete, checked copy. Backups must not copy the live file, which can change meanwhile."""
        tmp = target.with_name(target.name + ".new")
        tmp.unlink(missing_ok=True)
        copy = sqlite3.connect(tmp)
        try:
            self.db.backup(copy)
            copy.execute("PRAGMA journal_mode=DELETE")   # a single file, without side files
            if (result := copy.execute("PRAGMA integrity_check").fetchone()[0]) != "ok":
                raise sqlite3.DatabaseError(f"the copy is damaged: {result}")
        finally:
            copy.close()
        with open(tmp, "rb") as f:
            os.fsync(f.fileno())
        os.replace(tmp, target)

    def restore(self, file: Path) -> None:
        """Replaces everything with an earlier copy, after checking it. Raises DatabaseError if it can't be used."""
        copy = sqlite3.connect(file)
        try:
            if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("the file is damaged")
            tables = {r[0] for r in copy.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"kv", "boxes", "cats", "events"} <= tables:
                raise sqlite3.DatabaseError("not a backup of this app")
            if copy.execute("PRAGMA user_version").fetchone()[0] > SCHEMA_VERSION:
                raise sqlite3.DatabaseError("made by a newer version")
            copy.executescript(SCHEMA)   # adds what an older version didn't have
            for table, columns in self._columns(self.db).items():
                if self._columns(copy).get(table) != columns:
                    raise sqlite3.DatabaseError(f"unexpected columns in {table}")
            copy.execute("PRAGMA journal_mode=DELETE")
            copy.backup(self.db)
        finally:
            copy.close()
        self.db.execute("PRAGMA journal_mode=WAL")

    @staticmethod
    def _columns(db: sqlite3.Connection) -> dict[str, set[str]]:
        tables = ("kv", "boxes", "cats", "events", "photos", "months")
        return {t: {r[1] for r in db.execute(f"PRAGMA table_info({t})")} for t in tables}

    @contextmanager
    def transaction(self):
        """Saves everything inside together, or nothing. Must not contain an await."""
        self.in_transaction = True
        try:
            with self.db:
                yield
        finally:
            self.in_transaction = False

    def run(self, sql: str, *args) -> sqlite3.Cursor:
        if self.in_transaction:
            return self.db.execute(sql, args)
        with self.db:
            return self.db.execute(sql, args)

    def rows(self, sql: str, *args) -> list[dict]:
        return [dict(r) for r in self.db.execute(sql, args)]

    def one(self, sql: str, *args) -> dict | None:
        r = self.db.execute(sql, args).fetchone()
        return dict(r) if r else None

    def get(self, key: str, default=None):
        r = self.one("SELECT v FROM kv WHERE k=?", key)
        return json.loads(r["v"]) if r else default

    def set(self, key: str, value) -> None:
        self.run("INSERT INTO kv VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                 key, json.dumps(value))

    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.get("timezone") or "UTC")

    def now(self) -> datetime:
        return datetime.now(self.zone())

    def utc_offset(self) -> int:
        return int(self.now().utcoffset().total_seconds())

    # boxes
    def box(self, sn: str) -> dict | None:
        r = self.one("SELECT * FROM boxes WHERE sn=?", sn)
        if r:
            r["config"] = {**DEFAULT_CONFIG, **json.loads(r["config"])}
        return r

    def boxes(self) -> list[dict]:
        return [self.box(r["sn"]) for r in self.rows("SELECT sn FROM boxes ORDER BY last_seen=0, im_id")]

    def add_box(self, sn: str, token: str) -> dict:
        n = (self.one("SELECT MAX(im_id) m FROM boxes")["m"] or 200000) + 1
        self.run("INSERT INTO boxes (sn,im_id,name,token,bin_reset_at,config) VALUES (?,?,?,?,?,?)",
                 sn, n, "Litter box", token, int(time.time() * 1000), json.dumps(DEFAULT_CONFIG))
        return self.box(sn)

    def update_box(self, sn: str, **values) -> None:
        if "config" in values:
            values["config"] = json.dumps(values["config"])
        cols = ",".join(f"{k}=?" for k in values)   # keys come from code, never from requests
        self.run(f"UPDATE boxes SET {cols} WHERE sn=?", *values.values(), sn)

    def bin_emptied(self, sn: str) -> None:
        self.update_box(sn, bin_reset_at=int(time.time() * 1000))

    # cats
    def cats(self) -> list[dict]:
        return self.rows("SELECT * FROM cats ORDER BY id")

    def add_cat(self, **values) -> int:
        used = {c["color"] for c in self.cats()}
        values["color"] = next((i for i in range(COLORS) if i not in used), 0)
        cols, marks = ",".join(values), ",".join("?" * len(values))   # keys come from code, never from requests
        return self.run(f"INSERT INTO cats ({cols}) VALUES ({marks})", *values.values()).lastrowid

    def update_cat(self, cid: int, **values) -> None:
        cols = ",".join(f"{k}=?" for k in values)
        self.run(f"UPDATE cats SET {cols} WHERE id=?", *values.values(), cid)

    def delete_cat(self, cid: int) -> None:
        with self.transaction():
            self.run("UPDATE events SET cat_id=0 WHERE cat_id=?", cid)
            for table, key in (("photos", "cat_id"), ("months", "cat_id"), ("cats", "id")):
                self.run(f"DELETE FROM {table} WHERE {key}=?", cid)

    # events
    def add_event(self, sn: str, e: dict) -> bool:
        """False when the event was known already."""
        return bool(self.run(
            "INSERT OR IGNORE INTO events (sn,ts,type,event_type,cat_id,duration,weight) VALUES (?,?,?,?,?,?,?)",
            sn, e["ts"], e["type"], e["event_type"], e["cat_id"], e["duration"], e["weight"]).rowcount)

    def assign_visit(self, event_id: int, cat_id: int) -> None:
        self.run(f"UPDATE events SET cat_id=? WHERE id=? AND {IS_VISIT}", cat_id, event_id)
