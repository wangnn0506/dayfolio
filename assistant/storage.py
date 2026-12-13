import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
ZONE = ZoneInfo("Asia/Shanghai")


def now():
    return datetime.now(ZONE).isoformat(timespec="seconds")


@contextmanager
def database():
    path = Path(os.getenv("DAYNOTE_DB") or ROOT / "data/daynote.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=8)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def initialize():
    with database() as db:
        db.executescript(
            """
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS sessions(
          id TEXT PRIMARY KEY,title TEXT NOT NULL,pending TEXT, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS messages(
          id INTEGER PRIMARY KEY,session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
          request TEXT NOT NULL,role TEXT NOT NULL,content TEXT NOT NULL,status TEXT NOT NULL,
          created TEXT NOT NULL,receipt TEXT, UNIQUE(session,request,role));
        CREATE TABLE IF NOT EXISTS tasks(
          id INTEGER PRIMARY KEY,title TEXT NOT NULL,day TEXT NOT NULL,slot TEXT NOT NULL DEFAULT '',
          done INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS diaries(
          id INTEGER PRIMARY KEY,day TEXT NOT NULL UNIQUE,body TEXT NOT NULL,created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS wallpaper(id INTEGER PRIMARY KEY CHECK(id=1), jpeg BLOB NOT NULL);
        UPDATE messages SET status='stopped' WHERE status='running';
        """
        )
        if "generation" not in [
            r[1] for r in db.execute("PRAGMA table_info(messages)")
        ]:
            db.execute("ALTER TABLE messages ADD COLUMN generation TEXT")
