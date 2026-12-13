import json
import os
import re
from datetime import date, timedelta

import providers
from storage import database

WEEK = "一二三四五六日"


def resolve_day(text, today):
    iso = re.search(r"\d{4}-\d\d-\d\d", text)
    if iso:
        return date.fromisoformat(iso[0])
    weekday = re.search(r"(下周|上周|本周|周|星期)([一二三四五六日天])", text)
    if weekday:
        offset = WEEK.index(weekday[2].replace("天", "日")) - today.weekday()
        if weekday[1] == "下周" or (weekday[1] in ("周", "星期") and offset < 0):
            offset += 7
        if weekday[1] == "上周":
            offset -= 7
        return today + timedelta(days=offset)
    for word, days in (("后天", 2), ("明天", 1), ("昨天", -1), ("前天", -2)):
        if word in text:
            return today + timedelta(days=days)
    return today


def history(session, mid):
    with database() as db:
        rows = [
            dict(r)
            for r in db.execute(
                "SELECT role,content FROM messages WHERE session=? AND id<? ORDER BY id",
                (session, mid),
            )
        ]
    if len(rows) > max(4, int(os.getenv("CONTEXT_THRESHOLD", "16"))):
        excerpts = "；".join(
            ("用户" if r["role"] == "user" else "助手")
            + "："
            + re.split(r"[。\n]", journal_context(r["content"])[1])[0][:90]
            for r in rows[:-4]
        )
        rows = [
            dict(role="user", content="较早对话摘录摘要：" + excerpts[-3000:])
        ] + rows[-4:]
    return rows


def records():
    with database() as db:
        return {
            table: [
                dict(r)
                for r in db.execute(f"SELECT * FROM {table} ORDER BY day DESC,id DESC")
            ]
            for table in ("tasks", "diaries")
        }


def local_search(query, day, review=False):
    start = end = None
    if re.search("上周|本周|这周|周回顾", query) or review:
        start = day - timedelta(days=day.weekday() + (7 if "上周" in query else 0))
        end = start + timedelta(days=6)
    elif re.search(r"今天|昨天|前天|明天|\d{4}-\d\d-\d\d", query):
        start = end = resolve_day(query, day)
    term = re.sub(
        r"本地搜索|查找|找一下|搜索|我哪天|我|上周|本周|这周|写过什么|写了什么|提到的|提过|这件事|今天|昨天|前天|明天|查看|日记|任务|记录|周回顾|\d{4}-\d\d-\d\d|[？?：:\s]",
        "",
        query,
    )
    term = re.sub(
        r"^(?:的|看看|哪些|有哪些|有什么|列表)+|(?:有哪些|有什么|列表)$", "", term
    )
    hits = []
    for table, rows in records().items():
        if (
            (review or "日记" in query)
            and table != "diaries"
            or "任务" in query
            and table != "tasks"
        ):
            continue
        for row in rows:
            record_date = (
                row["created"][:10]
                if table == "tasks" and re.search("写过|写了什么|提过|提到", query)
                else row["day"]
            )
            if start and not str(start) <= record_date <= str(end):
                continue
            body = row.get("body", row.get("title", ""))
            if row.get("name"):
                body = row["name"] + "\n" + body
            needles = [term] + re.findall(r"[a-zA-Z0-9]+", term)
            if len(term) > 2:
                needles.extend(term[i : i + 2] for i in range(len(term) - 1))
            match = next((n for n in needles if n.lower() in body.lower()), None)
            if not review and term and match is None:
                continue
            at = body.lower().find((match or "").lower())
            snippet = body if review else body[max(0, at - 24) : max(0, at - 24) + 120]
            label = (
                "日记"
                if table == "diaries"
                else ("已完成任务" if row["done"] else "任务")
            )
            hits.append(
                f"{label} · {record_date}  {snippet}  [原记录](#{table}/{row['id']})"
            )
    period = f"{start} 至 {end}\n" if start else ""
    return period + ("\n\n".join(hits) if hits else "没有找到匹配的记录。")


def say(text, **kwargs):
    return dict(text=text, **kwargs)


def schedule(items):
    if not isinstance(items, list) or not 1 <= len(items) <= 40:
        raise ValueError("invalid plan")
    lines, clean = [], []
    for item in items:
        title = item["title"].strip()
        day = str(date.fromisoformat(item["day"]))
        slot = item.get("slot", "")
        if (
            not title
            or len(title) > 300
            or not isinstance(slot, str)
            or len(slot) > 80
            or not isinstance(item.get("deferred", False), bool)
        ):
            raise ValueError("invalid task")
        delayed = item.get("deferred") is True
        lines.append(
            f"{'需推迟' if delayed else day} · {slot}  {title}"
            + (f"（原定 {day}）" if delayed else "")
        )
        if not delayed:
            clean.append(dict(title=title, day=day, slot=slot))
    return say(
        "建议的安排\n\n"
        + "\n".join(lines)
        + "\n\n回复「按这个安排保存」可保存排入时段的任务。",
        pending={"kind": "plan", "items": clean},
    )


def duration_minutes(text):
    match = re.search(r"(\d+|[零一二两三四五六七八九十百千]+)\s*(?:个)?(小时|分钟)", text)
    if not match:
        return None
    number, unit = match.groups()
    if number.isdigit():
        amount = int(number)
    else:
        amount = digit = 0
        for char in number.replace("两", "二"):
            if char in "十百千":
                amount += (digit or 1) * {"十": 10, "百": 100, "千": 1000}[char]
                digit = 0
            else:
                digit = "零一二三四五六七八九".index(char)
        amount += digit
    return amount * (60 if unit == "小时" else 1)


def offline_plan(text, day):
    tasks = re.search(
        r"(?:[，,。]\s*(?:需要|要)|(?:任务是|任务[：:]))(.+?)(?:[，,。](?:先|帮|请)|$)",
        text,
    )
    total = duration_minutes(text[:tasks.start()]) if tasks else None
    if not total or not tasks or re.search("本周|这周|下周|截止|前完成", text):
        return say(
            "请给出当天可用的时长和任务，例如「明天下午有两小时，要改简历、复习 SQL，先帮我排一下」。多日或多截止日期排程需要配置 DeepSeek。"
        )
    names = [s.strip() for s in re.split(r"[、，,]|以及|和", tasks[1]) if s.strip()]
    clock = re.search(r"(\d{1,2}):(\d\d)", text)
    start = (
        int(clock[1]) * 60 + int(clock[2])
        if clock
        else (14 * 60 if "下午" in text else 19 * 60 if "晚上" in text else 9 * 60)
    )
    end = min(start + total, 1440)
    items = []
    for name in names:
        cost = duration_minutes(name)
        if cost is None:
            cost = max(30, total // len(names))
        delayed = start + cost > end
        fmt = lambda t: f"{t//60:02}:{t%60:02}"
        slot = f"需要 {cost} 分钟" if delayed else f"{fmt(start)}–{fmt(start+cost)}"
        items.append(dict(title=name, day=str(day), slot=slot, deferred=delayed))
        if not delayed:
            start += cost
    result = schedule(items)
    result[
        "text"
    ] += "\n未指定耗时的任务按可用时间均分，至少预留 30 分钟；起始时间可调整。"
    return result


async def public_search(query):
    if not providers.search_provider():
        return say(
            "尚未配置联网搜索服务，当前只能使用本地搜索或已配置模型的知识，无法核实最新资料。"
        )
    # Only public topic tokens from the current question may leave for Tavily.
    topic = re.split(r"[\n；;。]", query.strip().rstrip("。！？!?"))[-1].strip()
    if not topic or re.search(
        r"日记|刚才|我的|我今天|上面|聊天记录|@|https?://|\d{7,}", topic
    ):
        return say("请输入要公开检索的主题关键词。")
    topic = re.sub(
        r"^(?:(?:请|帮我|联网搜索|联网|搜索|查一下|查找|一下|关于|[：:，,\s])+)",
        "",
        topic,
    )[:120]
    if providers.search_provider() == "stackoverflow":
        # This endpoint already sorts recent questions by creation time.
        topic = re.sub(
            r"(?:最近|近期|最新)(?:都有|有)?(?:哪些|什么|的)?(?:相关的?)?(?:技术)?(?:问题|提问|问答)",
            " ", topic,
        ).strip()
    if providers.model_key():
        words = await providers.completion(
            [
                dict(
                    role="system",
                    content="仅从问题中摘取用于公开检索的必要关键词，以空格分隔。排除私人信息。",
                ),
                dict(role="user", content=topic),
            ]
        )
        topic = " ".join(w for w in words.split() if w in topic)[:120]
    if not providers.model_key():
        topic = re.sub(
            r"最近有什么|最近的|最新的?|相关的?|技术问题|有哪些|公开资料|Stack Overflow 上|近期的",
            " ",
            topic,
        ).strip()
        if len(topic) > 48 or re.search(r"[，,：:；;]|https?://|\d{7,}", topic):
            return say("请单独输入公开检索需要的几个关键词。")
    if not topic:
        return say("请输入公开检索的主题关键词。")
    results = await providers.search_web(topic)
    if not results:
        return say("联网搜索没有返回可用来源。")
    links = "\n".join(
        f"[{i}. {r[0].replace(']', '')}]({r[2]})" for i, r in enumerate(results, 1)
    )
    if not providers.model_key():
        return say(
            (
                "Stack Overflow 最近提问"
                if providers.search_provider() == "stackoverflow"
                else "网页检索结果"
            )
            + "\n\n"
            + "\n\n".join(r[1][:180] for r in results)
            + "\n\n"
            + links
        )
    return dict(
        stream=[
            dict(
                role="system",
                content=providers.PROMPT
                + "\n仅据提供的网页片段回答。以 [1] 这样的编号标注，链接由程序附上。",
            ),
            dict(
                role="user",
                content=json.dumps(
                    [topic, [(r[0], r[1]) for r in results]], ensure_ascii=False
                ),
            ),
        ],
        suffix="\n\n" + links,
    )


def journal_context(text):
    match=re.match(r"^【手账日期 (\d{4}-\d\d-\d\d)】\n",text)
    if not match:
        return None,text
    try:
        selected = date.fromisoformat(match[1])
    except ValueError:
        return None,text
    return selected, text[match.end():]


INTENT_PROMPT = (providers.ROOT / "intent_prompt.txt").read_text()
DATE_WORD = r"今天|明天|后天|昨天|前天|(?:下周|上周|本周|周|星期)[一二三四五六日天]|\d{4}-\d\d-\d\d"


def record_day(item, text, sent_day, selected):
    when = item.get("when", "")
    # Undated records belong to the selected journal day, even if the
    # classifier inferred "今天" from the surrounding conversation.
    if not isinstance(when, str) or not when or when not in text:
        return str(selected)
    if re.search(DATE_WORD, when):
        return str(resolve_day(when, sent_day))
    return date.fromisoformat(item["day"]).isoformat()


def natural_tasks(items, text, sent_day, selected):
    if not isinstance(items, list) or not 1 <= len(items) <= 40:
        raise ValueError("invalid task list")
    tasks = []
    for item in items:
        title, slot = item["title"], item.get("slot", "")
        if not isinstance(title, str) or not title.strip() or len(title) > 300 or title not in text:
            raise ValueError("unquoted task")
        if not isinstance(slot, str) or len(slot) > 80 or slot not in text:
            raise ValueError("unquoted time")
        tasks.append(dict(title=title, day=record_day(item, text, sent_day, selected), slot=slot))
    return say("", write=("tasks", tasks))


async def classify(messages):
    # A malformed classifier reply is safe to retry before any write.
    for attempt in range(2):
        raw = await providers.completion(messages, True)
        try:
            result = json.loads(raw)
            if isinstance(result, dict) and isinstance(result.get("kind"), str):
                return result
        except json.JSONDecodeError:
            pass
        if attempt == 0:
            messages = [dict(role="system", content=messages[0]["content"] +
                             "\n仅输出含 kind 的 JSON 对象，无须模拟助手回复或保存回执。"), messages[1]]
    raise ValueError("invalid intent JSON")


def update_task(text, day):
    m = re.match(r"(完成|延期|推迟|修改)(?:任务)?[：:\s]*(.+)", text)
    if not m:
        return say("请写明任务名和变更，例如「完成任务：交周报」。")
    operation, raw = m.groups()
    title = raw.strip()
    if operation == "完成":
        changes = {"done": 1}
    elif operation == "修改":
        parts = re.split(r"改为|改成", raw, maxsplit=1)
        if len(parts) != 2 or not parts[1].strip():
            return say("请写明原任务名和新名称，例如「修改任务：交周报改为提交周报终稿」。")
        title = parts[0].strip()
        changes = {"title": parts[1].strip()}
    else:
        # Use the last delimiter so titles like 到店取货 stay intact.
        move = re.fullmatch(r"(.*)(?:至|到)([^至到]+)", raw)
        if not move or not re.search(DATE_WORD, move[2]):
            return say("请给出新的具体日期，例如「延期任务：交周报到下周五」。")
        title = move[1].strip()
        changes = {"day": str(resolve_day(move[2], day)), "slot": ""}
    if not title:
        return say("请写明要变更的任务名。")
    tasks = records()["tasks"]
    matches = [row for row in tasks if title in row["title"]]
    if not matches and operation in ("延期", "推迟"):
        # Also accept “交周报延期到下周五”.
        short_title = re.sub(r"(?:延期|推迟)$", "", title).strip()
        if short_title and short_title != title:
            matches = [row for row in tasks if short_title in row["title"]]
    if len(matches) == 1:
        return say("", write=("update", matches[0]["id"], changes))
    if matches:
        return say(
            "请选择任务编号：\n"
            + "\n".join(f"#{r['id']} · {r['day']} {r['title']}" for r in matches),
            pending=dict(
                kind="choose", ids=[r["id"] for r in matches], changes=changes
            ),
        )
    return say("没有找到这个任务。")


async def respond(session, mid, text, sent, pending):
    day = date.fromisoformat(sent[:10])
    selected,text = journal_context(text)
    journal_day = selected or day
    scope = f"\n用户正在手账中查看 {journal_day}，未指定日期的记录和安排使用这一天；今天、明天等相对词按发送时间计算。"
    past = history(session, mid)
    context = (
        [dict(role="system", content=providers.PROMPT + "\n当前时间 " + sent + scope)]
        + past
        + [dict(role="user", content=text)]
    )
    m = re.fullmatch(r"(?:记日记|写日记|追加日记)[：:](.+)", text, re.S)
    if m:
        if not m[1].strip():
            return say("想记下什么内容？")
        return say("", write=("journal", str(journal_day), m[1]))
    if re.fullmatch(r"(?:请)?(?:帮我)?(?:把|将)?刚才(?:的)?(?:想法|感想|那段话|内容|的话)?(?:记成|记入|写进|记为)(?:今天的?)?日记[。！]?", text):
        with database() as db:
            previous = db.execute(
                "SELECT content FROM messages WHERE session=? AND role='user' AND id<? ORDER BY id DESC LIMIT 1",
                (session, mid),
            ).fetchone()
        original = journal_context(previous[0])[1] if previous else ""
        return (
            say("", write=("journal", str(day if "今天" in text else journal_day), original))
            if original
            else say("想记下哪段原话？")
        )
    if re.fullmatch(
        r"(?:请)?(?:按这个安排(?:保存)?|记下来|保存计划|确认保存)[。！]?", text
    ):
        if pending.get("kind") == "plan" and pending["items"]:
            return say("", write=("tasks", pending["items"]), pending={})
        if pending.get("kind") == "journal":
            return say(
                "", write=("journal", pending["day"], pending["body"]), pending={}
            )
        return say("当前没有待保存的草稿。")
    if re.fullmatch("确认替换|替换原文", text) and pending.get("kind") == "polish":
        return say("", write=("replace", pending), pending={})
    explicit_date = re.search(r"今天|明天|后天|昨天|前天|(?:周|星期)[一二三四五六日天]|\d{4}-\d\d-\d\d",text)
    target = resolve_day(text, day) if explicit_date else journal_day
    m = re.match(r"(?:添加|新增)任务[：:]\s*(.+)", text)
    if m:
        return say("", write=("tasks", [dict(title=m[1], day=str(target), slot="")]))
    if pending.get("kind") == "choose" and re.fullmatch(r"#?\d+", text):
        ident = int(text.strip("#"))
        if ident not in pending["ids"]:
            return say("请选择列表中显示的任务编号。")
        return say("", write=("update", ident, pending["changes"]), pending={})
    if re.match(r"(完成|延期|推迟|修改)(?:任务)?[：:\s]+", text):
        return update_task(text, day)
    if not providers.model_key() and re.match(r"(完成|延期|推迟|修改)", text):
        return update_task(text, day)
    # Explicit searches also work offline and do not need chat history for classification.
    if re.match(r"^(?:请)?(?:联网搜索|搜索公开网页|帮我查一下.*(?:最新|公开网页))", text):
        return await public_search(text)
    local_query = re.search(
        r"^本地搜索|^(?:我哪天|我上周|找一下我).*?(?:提过|写过|提到)|^(?:查看|看看|找一下|找找|检索).*?(任务|记录|日记)|^(?:我的|今天的|昨天的)(任务|日记)(?:有哪些|是什么|列表)?[？?]?$",
        text,
    )
    if re.match(r"^本地搜索[：:]", text):
        return say(local_search(text, day))

    kind = None
    if providers.model_key():
        payload = {"当前消息": text, "对话上下文": past}
        if re.search("安排|计划|规划", text):
            payload["未完成任务"] = [r for r in records()["tasks"] if not r["done"]]
        classifier = [
            dict(role="system", content=INTENT_PROMPT + "\n消息发送时间 " + sent + scope),
            dict(role="user", content=json.dumps(payload, ensure_ascii=False)),
        ]
        intent = await classify(classifier)
        kind = intent["kind"]
        if kind == "task":
            try:
                return natural_tasks(intent["items"], text, day, journal_day)
            except (KeyError, TypeError, ValueError):
                return say("请再说一次具体要做的事和时间，好让我准确记为待办。")
        if kind == "update":
            return update_task(text, day)
        if kind == "journal":
            return say("", write=("journal", record_day(intent, text, day, journal_day), text))
        if kind == "plan":
            return schedule(intent["items"])
        if kind == "clarify":
            return say(intent["question"])
        if kind == "chat":
            return dict(stream=context)
        if kind not in ("local", "web", "review", "polish"):
            raise ValueError("unrecognized intent")

    if kind == "review" or (not kind and ("周回顾" in text or "周总结" in text)):
        excerpts = local_search(text, day, True)
        if providers.model_key() and "原记录" in excerpts:
            return dict(
                stream=[
                    context[0],
                    dict(
                        role="user",
                        content="仅根据这些已保存的日记做简短周回顾，标注日期。\n"
                        + excerpts,
                    ),
                ],
                suffix="\n\n" + excerpts,
            )
        return say("每周回顾 · 日记摘录\n" + excerpts)
    if kind == "polish" or (not kind and ("整理一下" in text or "润色" in text)):
        candidates = [r for r in records()["diaries"] if r["day"] == str(target)]
        entry = next((r for r in candidates if r.get("journal_key") is None), None)
        if entry is None and len(candidates) > 1:
            return say(f"{target} 有多篇手账随笔，请在日笺手账中选定要编辑的原文。")
        if entry is None and candidates:
            entry = candidates[0]
        if not entry:
            return say(f"{target} 还没有日记。")
        if not providers.model_key():
            return say("日记润色需要配置 DeepSeek。原文可在日记页编辑。")
        draft = await providers.completion(
            [
                context[0],
                dict(
                    role="user",
                    content="润色以下日记，只返回润色稿：\n" + entry["body"],
                ),
            ]
        )
        return say(
            f"{target} 润色稿\n\n{draft}\n\n回复「确认替换」可更新原文。",
            pending=dict(kind="polish", id=entry["id"], old=entry["body"], body=draft),
        )
    if kind == "local" or (not kind and local_query):
        lookup = re.sub("当天|这一天|这天", str(journal_day), text)
        if kind == "local" and not local_query:
            period = re.search(r"上周|本周|这周|" + DATE_WORD, lookup)
            lookup = (period[0] if period else "") + intent["keyword"]
        return say(local_search(lookup, day))
    if kind == "web" or (not kind and re.search("最新|联网|公开网页|技术问题|帮我查一下", text)):
        return await public_search(text)
    if re.search("安排|排一下|计划|规划", text):
        return offline_plan(text, target)
    if "搜索" in text or "查找" in text:
        return say(
            "想查个人记录还是公开网页？可输入「本地搜索：关键词」或「联网搜索：关键词」。"
        )
    return say(
        "当前为本地模式。配置 DeepSeek 后可自动识别待办、随笔并回答问题。也可直接输入「添加任务：…」或「记日记：…」。"
    )
