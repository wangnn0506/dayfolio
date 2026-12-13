"""Dayfolio's calendar view over the shared task, diary and meal tables."""
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Dict, List
import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from storage import database, now

router = APIRouter()
KINDS = ("tasks", "notes", "meals")


class Item(BaseModel):
    id: str = Field(min_length=1, max_length=160)
    name: str = ""
    body: str = ""
    done: bool = False
    meal: str = ""


class Day(BaseModel):
    tasks: List[Item] = Field(default_factory=list)
    notes: List[Item] = Field(default_factory=list)
    meals: List[Item] = Field(default_factory=list)


class Snapshot(BaseModel):
    days: Dict[date, Day]
    revision: str


def prepare():
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if "journal_key" not in {r[1] for r in db.execute("PRAGMA table_info(diaries)")}:
            db.execute("ALTER TABLE diaries RENAME TO legacy_diaries")
            db.execute("""CREATE TABLE diaries(id INTEGER PRIMARY KEY AUTOINCREMENT,
                        day TEXT NOT NULL,body TEXT NOT NULL,created TEXT NOT NULL,
                        journal_key TEXT UNIQUE,name TEXT NOT NULL DEFAULT '')""")
            db.execute("INSERT INTO diaries(id,day,body,created) SELECT id,day,body,created FROM legacy_diaries")
            db.execute("DROP TABLE legacy_diaries")
            db.execute("CREATE UNIQUE INDEX daily_diary ON diaries(day) WHERE journal_key IS NULL")
            db.execute("ALTER TABLE tasks RENAME TO legacy_tasks")
            db.execute("""CREATE TABLE tasks(id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL,day TEXT NOT NULL,slot TEXT NOT NULL DEFAULT '',
                        done INTEGER NOT NULL DEFAULT 0,created TEXT NOT NULL,journal_key TEXT UNIQUE)""")
            db.execute("INSERT INTO tasks(id,title,day,slot,done,created) SELECT id,title,day,slot,done,created FROM legacy_tasks")
            db.execute("DROP TABLE legacy_tasks")
        db.execute("""CREATE TABLE IF NOT EXISTS meals(id TEXT PRIMARY KEY,day TEXT NOT NULL,
                    name TEXT NOT NULL,body TEXT NOT NULL,meal TEXT NOT NULL)""")
        db.execute("CREATE TABLE IF NOT EXISTS migrations(name TEXT PRIMARY KEY)")
        source = os.environ.get("DAYFOLIO_LEGACY_JSON")
        if source is None and not os.environ.get("DAYNOTE_DB"):
            source = Path.home() / "Library/Application Support/Dayfolio/days.json"
        if source and Path(source).is_file() and not db.execute("SELECT 1 FROM migrations WHERE name='days.json'").fetchone():
            days = Snapshot(days=json.loads(Path(source).read_text()),revision="").model_dump(mode="json")["days"]
            apply(db,{},days)
            db.execute("INSERT INTO migrations VALUES('days.json')")

        if "completed_day" not in {r[1] for r in db.execute("PRAGMA table_info(tasks)")}:
            db.execute("ALTER TABLE tasks ADD COLUMN completed_day TEXT")
            # Old checkmarks have no timestamp. Their journal day is the best available date.
            db.execute("UPDATE tasks SET completed_day=day WHERE done=1")
        db.execute("""CREATE TRIGGER IF NOT EXISTS task_checked AFTER UPDATE OF done ON tasks
                    WHEN NEW.done != OLD.done BEGIN
                    UPDATE tasks SET completed_day=CASE WHEN NEW.done=1 THEN date('now','+8 hours') END
                    WHERE id=NEW.id; END""")
        db.execute("""CREATE TRIGGER IF NOT EXISTS task_created_done AFTER INSERT ON tasks
                    WHEN NEW.done=1 BEGIN
                    UPDATE tasks SET completed_day=date('now','+8 hours') WHERE id=NEW.id; END""")


def snapshot(db):
    days = {}
    def add(day, kind, item):
        days.setdefault(day,{k:[] for k in KINDS})[kind].append(item)
    for r in db.execute("SELECT * FROM tasks ORDER BY id"):
        task=dict(id=r["journal_key"] or f"task:{r['id']}",name=r["title"],done=bool(r["done"]))
        if r["slot"]:
            task["slot"]=r["slot"]
        add(r["day"],"tasks",task)
    for r in db.execute("SELECT * FROM diaries ORDER BY id"):
        add(r["day"],"notes",dict(id=r["journal_key"] or f"diary:{r['id']}",name=r["name"],body=r["body"]))
    for r in db.execute("SELECT * FROM meals ORDER BY rowid"):
        add(r["day"],"meals",{k:r[k] for k in ("id","name","body","meal")})
    digest=hashlib.sha256(json.dumps(days,sort_keys=True).encode()).hexdigest()
    return {"days":days,"revision":digest}


def entries(days):
    index={}
    for day, group in days.items():
        for kind in KINDS:
            for item in group[kind]:
                key = kind,item["id"]
                if key in index:
                    raise HTTPException(422,"记录编号重复")
                # Each kind has its own fields. Preserve text exactly.
                fields={"tasks":("name","done"),"notes":("name","body"),"meals":("name","body","meal")}[kind]
                index[key] = day,{k:item[k] for k in fields}
    return index


def apply(db,before,after):
    old,new=entries(before),entries(after)
    for kind,key in dict.fromkeys([*old,*new]):
        entry=(kind,key)
        if old.get(entry)==new.get(entry):
            continue
        table={"notes":"diaries","tasks":"tasks","meals":"meals"}[kind]
        native = kind!="meals" and key.startswith("task:" if kind=="tasks" else "diary:")
        column="id" if native or kind=="meals" else "journal_key"
        ident=key.split(":",1)[1] if native else key
        if entry not in new:
            db.execute(f"DELETE FROM {table} WHERE {column}=?",(ident,))
            continue
        day,values=new[entry]
        fields=dict(day=day,**values)
        if kind=="tasks":
            fields["title"]=fields.pop("name")
            if entry in old and old[entry][0]!=day:
                fields["slot"]=""
        if entry in old:
            setters=",".join(f"{f}=?" for f in fields)
            db.execute(f"UPDATE {table} SET {setters} WHERE {column}=?",[*fields.values(),ident])
        else:
            if native:
                raise HTTPException(422,"新记录需要独立编号")
            fields[column]=ident
            if kind!="meals":
                fields["created"]=now()
            cols=",".join(fields)
            placeholders=",".join("?" for f in fields)
            db.execute(f"INSERT INTO {table}({cols}) VALUES({placeholders})",list(fields.values()))


@router.get("/api/journal")
def read_journal():
    with database() as db:
        db.execute("BEGIN")
        return snapshot(db)


@router.put("/api/journal")
def write_journal(body:Snapshot):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        current=snapshot(db)
        if current["revision"]!=body.revision:
            raise HTTPException(409,"记录已在其他窗口更新，请核对后重试")
        apply(db,current["days"],body.model_dump(mode="json")["days"])
        return snapshot(db)
