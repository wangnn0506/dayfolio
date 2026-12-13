import asyncio
import json
from contextlib import asynccontextmanager, suppress
from datetime import date
from uuid import UUID, uuid4
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import StreamingResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict

import assistant_core as core
import providers
import journal
import weekly
from storage import ROOT, database, initialize, now


@asynccontextmanager
async def lifespan(app):
    initialize()
    journal.prepare()
    weekly.prepare()
    worker = asyncio.create_task(weekly.publish_loop())
    try:
        yield
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker


app = FastAPI(title="日笺 · Dayfolio", lifespan=lifespan)
app.include_router(journal.router)
app.include_router(weekly.router)


class Chat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: UUID
    message: str = Field(min_length=1, max_length=16000)
    request_id: UUID


class Edit(BaseModel):
    body: Optional[str] = Field(default=None, min_length=1, max_length=100000)
    title: Optional[str] = Field(default=None, min_length=1, max_length=300)
    day: Optional[date] = None
    done: Optional[bool] = None


@app.get("/api/wallpaper")
def current_wallpaper():
    with database() as db:
        row = db.execute("SELECT jpeg FROM wallpaper WHERE id=1").fetchone()
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    if row is None:
        return Response(status_code=204, headers=headers)
    return Response(row[0], media_type="image/jpeg", headers=headers)


@app.put("/api/wallpaper", status_code=204)
async def save_wallpaper(request: Request):
    if request.headers.get("content-type") != "image/jpeg":
        raise HTTPException(415, "需要 JPEG 图片")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 8 * 1024 * 1024:
            raise HTTPException(413, "图片太大")
        data.extend(chunk)
    if not data.startswith(bytes.fromhex("ffd8ff")) or not data.endswith(bytes.fromhex("ffd9")):
        raise HTTPException(422, "图片格式无效")
    with database() as db:
        db.execute("INSERT OR REPLACE INTO wallpaper VALUES(1,?)", (data,))
    return Response(status_code=204)


@app.delete("/api/wallpaper", status_code=204)
def reset_wallpaper():
    with database() as db:
        db.execute("DELETE FROM wallpaper WHERE id=1")
    return Response(status_code=204)


@app.get("/api/status")
def status():
    return dict(
        app="dayfolio",
        model=bool(providers.model_key()),
        web=bool(providers.search_provider()),
        date=now()[:10],
    )


@app.get("/api/records")
def all_records():
    return core.records()


@app.patch("/api/records/{table}/{ident}")
def edit(table: str, ident: int, body: Edit):
    fields = body.model_dump(exclude_none=True, mode="json")
    allowed = {"diaries": {"body"}, "tasks": {"day", "done", "title"}}
    if table not in allowed or not fields or not fields.keys() <= allowed[table]:
        raise HTTPException(422, "无效的记录字段")
    assignments = [f"{key}=?" for key in fields]
    values = list(fields.values())
    if "day" in fields:
        assignments.append("slot=CASE WHEN day=? THEN slot ELSE '' END")
        values.append(fields["day"])
    with database() as db:
        changed = db.execute(
            f"UPDATE {table} SET " + ",".join(assignments) + " WHERE id=?",
            [*values, ident],
        )
        if not changed.rowcount:
            raise HTTPException(404, "找不到记录")
    return {"ok": True}


@app.get("/api/sessions")
def sessions():
    with database() as db:
        return [
            dict(r)
            for r in db.execute("SELECT id,title FROM sessions ORDER BY rowid DESC")
        ]


@app.post("/api/sessions")
def create_session():
    ident = str(uuid4())
    with database() as db:
        db.execute("INSERT INTO sessions VALUES(?,?,NULL,?)", (ident, "新对话", now()))
    return {"id": ident}


@app.delete("/api/sessions/{sid}")
def remove_session(sid: UUID):
    with database() as db:
        db.execute("DELETE FROM sessions WHERE id=?", (str(sid),))
    return {"ok": True}


@app.get("/api/sessions/{sid}/messages")
def messages(sid: UUID, latest: bool = False):
    query = "SELECT request,role,content,status,created FROM messages WHERE session=? ORDER BY id"
    with database() as db:
        if latest:
            rows = db.execute(query + " DESC LIMIT 2", (str(sid),)).fetchall()
            return [dict(row) for row in reversed(rows)]
        return [dict(row) for row in db.execute(query, (str(sid),))]


def execute(db, action):
    kind, *args = action
    if kind == "tasks":
        lines = []
        for item in args[0]:
            if not 0 < len(item["title"]) <= 300:
                raise ValueError("invalid title")
            record = db.execute(
                "INSERT INTO tasks(title,day,slot,created) VALUES(?,?,?,?)",
                (item["title"], item["day"], item["slot"], now()),
            )
            lines.append(
                f"{item['day']} {item['slot']} · [{item['title']}](#tasks/{record.lastrowid})"
            )
        return f"已保存 {len(lines)} 项任务\n\n" + "\n".join(lines)
    if kind == "journal":
        day, body = args
        db.execute(
            """INSERT INTO diaries(day,body,created) VALUES(?,?,?) ON CONFLICT(day) WHERE journal_key IS NULL
                      DO UPDATE SET body=diaries.body || char(10) || excluded.body""",
            (day, body, now()),
        )
        ident = db.execute("SELECT id FROM diaries WHERE day=? AND journal_key IS NULL", (day,)).fetchone()[0]
        return f"日记已保存 · {day}\n\n{body}\n\n[查看原文](#diaries/{ident})"
    if kind == "replace":
        p = args[0]
        changed = db.execute(
            "UPDATE diaries SET body=? WHERE id=? AND body=?",
            (p["body"], p["id"], p["old"]),
        )
        return (
            "日记已保存。" if changed.rowcount else "原文已经变化，请重新生成润色稿。"
        )
    if kind == "update":
        ident, changes = args
        if not changes or not changes.keys() <= {"day", "done", "title", "slot"}:
            raise ValueError("invalid update")
        changed = db.execute(
            "UPDATE tasks SET " + ",".join(f"{k}=?" for k in changes) + " WHERE id=?",
            [*changes.values(), ident],
        )
        return (
            f"任务已更新 · {changes.get('day','')} [查看任务](#tasks/{ident})"
            if changed.rowcount
            else "任务已不存在。"
        )
    raise ValueError("unknown action")


def packet(**values):
    return "data: " + json.dumps(values, ensure_ascii=False) + "\n\n"


async def chunks(value):
    for i in range(0, len(value), 12):
        yield value[i : i + 12]
        await asyncio.sleep(0.018)


def response_stream(source):
    return StreamingResponse(
        source,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def start(body, regen=False):
    sid, rid, text = str(body.session_id), str(body.request_id), body.message
    sent = now()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        session = db.execute(
            "SELECT pending FROM sessions WHERE id=?", (sid,)
        ).fetchone()
        if not session:
            raise HTTPException(404, "会话不存在")
        pending = json.loads(session[0] or "{}")
        existing = db.execute(
            "SELECT * FROM messages WHERE session=? AND request=? ORDER BY id",
            (sid, rid),
        ).fetchall()
        if existing and existing[0]["content"] != text:
            raise HTTPException(409, "请求编号已用于其他消息")
        if db.execute(
            "SELECT 1 FROM messages WHERE session=? AND status='running'", (sid,)
        ).fetchone():
            raise HTTPException(409, "此会话仍在生成回复")
        receipt = None
        if existing:
            user, answer = existing
            if not regen:

                async def replay():
                    yield packet(delta=answer["content"])
                    yield packet(status=answer["status"])

                return response_stream(replay())
            if (
                db.execute(
                    "SELECT max(id) FROM messages WHERE session=?", (sid,)
                ).fetchone()[0]
                != answer["id"]
            ):
                raise HTTPException(409, "仅可重新生成最后一条回复")
            mid, aid, sent, receipt = (
                user["id"],
                answer["id"],
                user["created"],
                answer["receipt"],
            )
            db.execute(
                "UPDATE messages SET status='running',content='' WHERE id=?", (aid,)
            )
        else:
            if regen:
                raise HTTPException(404, "找不到原请求")
            mid = db.execute(
                "INSERT INTO messages(session,request,role,content,status,created) VALUES(?,?,'user',?,'done',?)",
                (sid, rid, text, sent),
            ).lastrowid
            aid = db.execute(
                "INSERT INTO messages(session,request,role,content,status,created) VALUES(?,?,'assistant','','running',?)",
                (sid, rid, sent),
            ).lastrowid
            db.execute(
                "UPDATE sessions SET title=? WHERE id=? AND title='新对话'",
                (core.journal_context(text)[1][:22], sid),
            )

        generation = str(uuid4())
        db.execute("UPDATE messages SET generation=? WHERE id=?", (generation, aid))

    async def generate():
        status = "stopped"
        try:
            result = (
                {"text": receipt}
                if receipt is not None
                else await core.respond(sid, mid, text, sent, pending)
            )
            with database() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT status FROM messages WHERE id=? AND generation=?",
                    (aid, generation),
                ).fetchone()
                if not row or row[0] != "running":
                    yield packet(status="stopped")
                    return
                if "write" in result:
                    result["text"] = execute(db, result["write"])
                if "pending" in result:
                    db.execute(
                        "UPDATE sessions SET pending=? WHERE id=?",
                        (json.dumps(result["pending"]), sid),
                    )
                if "write" in result or "pending" in result:
                    db.execute(
                        "UPDATE messages SET receipt=? WHERE id=?",
                        (result["text"], aid),
                    )
            source = (
                providers.stream_model(result["stream"])
                if "stream" in result
                else chunks(result["text"])
            )

            async def output():
                async for token in source:
                    yield token
                if result.get("suffix"):
                    yield result["suffix"]

            async for token in output():
                with database() as db:
                    changed = db.execute(
                        "UPDATE messages SET content=content||? WHERE id=? AND generation=? AND status='running'",
                        (token, aid, generation),
                    )
                if not changed.rowcount:
                    break
                yield packet(delta=token)
            else:
                status = "done"
        except Exception:
            status = "error"
            error = "本次回复未完成，请检查输入、服务配置或网络后重新生成。"
            with database() as db:
                db.execute(
                    "UPDATE messages SET content=content||? WHERE id=? AND generation=? AND status='running'",
                    (error, aid, generation),
                )
            yield packet(delta=error)
        finally:
            with database() as db:
                db.execute(
                    "UPDATE messages SET status=? WHERE id=? AND generation=? AND status='running'",
                    (status, aid, generation),
                )
        yield packet(status=status)

    return response_stream(generate())


@app.post("/api/chat")
async def chat(body: Chat):
    return start(body)


@app.post("/api/regenerate")
async def regenerate(body: Chat):
    return start(body, True)


@app.post("/api/sessions/{sid}/stop/{rid}")
async def stop(sid: UUID, rid: UUID):
    with database() as db:
        db.execute(
            "UPDATE messages SET status='stopped' WHERE session=? AND request=? AND status='running'",
            (str(sid), str(rid)),
        )
    return {"ok": True}


@app.get("/",include_in_schema=False)
def home():
    return RedirectResponse("/journal/")


app.mount("/journal",StaticFiles(directory=ROOT.parent/"web",html=True),name="journal")
