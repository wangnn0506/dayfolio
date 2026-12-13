import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

import assistant_core as core
import providers
from main import app


class AssistantTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        env = patch.dict(
            os.environ,
            DAYNOTE_DB=str(Path(sandbox.name) / "test.db"),
            DEEPSEEK_API_KEY="",
            TAVILY_API_KEY="",
            SEARCH_PROVIDER="",
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app).__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.sid = self.client.post("/api/sessions").json()["id"]

    def chat(self, text, rid=None, regen=False):
        rid = rid or str(uuid4())
        r = self.client.post(
            "/api/regenerate" if regen else "/api/chat",
            json=dict(session_id=self.sid, message=text, request_id=rid),
        )
        r.raise_for_status()
        events = [
            json.loads(line[6:])
            for line in r.text.splitlines()
            if line.startswith("data: ")
        ]
        self.assertEqual(events[-1]["status"], "done", events)
        return "".join(e.get("delta", "") for e in events)

    def rows(self):
        return self.client.get("/api/records").json()

    def test_week_review_uses_completion_date_and_only_in_scope_records(self):
        from storage import now
        from datetime import timedelta
        today = date.fromisoformat(now()[:10])
        old = str(today - timedelta(days=14))
        self.chat("添加任务：" + old + " 校对旧计划")
        self.chat("添加任务：未完成内容")
        self.chat("记日记：这周留下的想法")
        self.chat("【手账日期 " + old + "】\n记日记：过期随笔")
        self.chat("完成任务：校对旧计划")
        url = "/api/weekly-review?day=" + str(today)
        with patch.dict(os.environ, DEEPSEEK_API_KEY="test"), patch.object(
            providers, "completion", AsyncMock(return_value="总结正文")
        ) as model:
            result = self.client.post(url).json()
            material = model.await_args.args[0][-1]["content"]
            self.assertIn("这周留下的想法", material)
            self.assertIn("校对旧计划", material)
            self.assertNotIn("未完成内容", material)
            self.assertNotIn("过期随笔", material)
            self.assertEqual(len(result["sources"]), 2)
            self.client.patch("/api/records/tasks/1", json={"done": False})
            result = self.client.post(url).json()
            self.assertEqual(len(result["sources"]), 1)
            self.assertIn("#diaries/", result["sources"][0]["ref"])

    def test_retry_confirmation_and_regenerate(self):
        self.chat("明天下午有两小时，要改简历、复习 SQL，先帮我排一下")
        self.assertFalse(self.rows()["tasks"])
        rid = str(uuid4())
        confirmation = self.chat("按这个安排保存", rid)
        self.assertEqual(self.chat("按这个安排保存", rid), confirmation)
        self.assertEqual(self.chat("按这个安排保存", rid, True), confirmation)
        self.assertEqual(len(self.rows()["tasks"]), 2)
        self.assertIn("14:00", confirmation)

    def test_defer_insufficient_time(self):
        result = self.chat(
            "今天下午有一小时，要整理文档45分钟、开会30分钟，先帮我排一下"
        )
        self.assertIn("需推迟", result)
        self.chat("记下来")
        self.assertEqual(len(self.rows()["tasks"]), 1)

    def test_task_names_containing_command_delimiters(self):
        self.chat("添加任务：交周报")
        self.assertIn("没有找到", self.chat("完成任务：到店取货"))
        self.chat("添加任务：到店取货")
        self.chat("修改任务：到店取货改为到店取件")
        self.chat("延期任务：到店取件到2027-03-08")
        self.chat("完成任务：到店取件")
        tasks = {row["title"]: row for row in self.rows()["tasks"]}
        self.assertFalse(tasks["交周报"]["done"])
        self.assertTrue(tasks["到店取件"]["done"])
        self.assertEqual(tasks["到店取件"]["day"], "2027-03-08")
        self.assertIn("任务名", self.chat("延期任务：到明天"))

    def test_plan_uses_explicit_chinese_durations(self):
        plan = self.chat("明天下午有一小时，要复习 SQL 两小时、练字四十五分钟，先帮我排一下")
        self.assertIn("需推迟 · 需要 120 分钟", plan)
        self.assertIn("14:00–14:45", plan)
        self.chat("按这个安排保存")
        self.assertEqual([row["title"] for row in self.rows()["tasks"]], ["练字四十五分钟"])

    def test_patch_preserves_slot_until_day_changes(self):
        self.chat("明天下午有两小时，要改简历，先帮我排一下")
        self.chat("按这个安排保存")
        task, = self.rows()["tasks"]
        url = f"/api/records/tasks/{task['id']}"
        self.assertTrue(task["slot"])
        self.client.patch(url, json={"title": "改简历终稿", "day": task["day"]}).raise_for_status()
        self.assertEqual(self.rows()["tasks"][0]["slot"], task["slot"])
        new_day = "2035-01-01" if task["day"] != "2035-01-01" else "2035-01-02"
        self.client.patch(url, json={"day": new_day}).raise_for_status()
        self.assertEqual(self.rows()["tasks"][0]["slot"], "")

    def test_diary_independence_and_retry(self):
        text = "记日记：今天第一次把自己的项目讲清楚了"
        rid = str(uuid4())
        self.chat(text, rid)
        self.chat(text, rid, True)
        self.chat("追加日记：第二段原文")
        self.assertIn("#diaries/", self.chat("我哪天提过讲项目这件事"))
        self.client.delete("/api/sessions/" + self.sid)
        self.assertEqual(
            self.rows()["diaries"][0]["body"], text.split("：")[1] + "\n第二段原文"
        )

    def test_dates_and_ambiguous_task_update(self):
        self.assertEqual(
            core.resolve_day("下周五", date(2026, 12, 27)), date(2027, 1, 1)
        )
        self.assertEqual(core.resolve_day("明天", date(2026, 12, 31)), date(2027, 1, 1))
        for _ in range(2):
            self.chat("添加任务：交周报")
        self.assertIn("请选择", self.chat("延期任务：交周报到下周五"))
        self.chat("#2")
        self.assertIn("请选择", self.chat("完成任务：交周报"))
        self.chat("#1")
        self.assertEqual([r["id"] for r in self.rows()["tasks"] if r["done"]], [1])

    def test_summary_and_authoritative_review(self):
        with patch.dict(os.environ, CONTEXT_THRESHOLD="4"):
            self.chat("记日记：第一天")
            self.chat("本地搜索：第一天")
            self.chat("本地搜索：第一天")
            rows = core.history(self.sid, 10000)
            self.assertEqual(len(rows), 5)
            self.assertIn("摘要", rows[0]["content"])
            self.client.patch("/api/records/diaries/1", json={"body": "编辑过的原文"})
            review = self.chat("做周回顾")
            self.assertIn("编辑过的原文", review)
            self.assertNotIn("第一天", review)

    def test_polish_requires_confirmation(self):
        self.chat("记日记：今天  写完了")
        with patch.dict(os.environ, DEEPSEEK_API_KEY="mock"), patch.object(
            providers, "completion", AsyncMock(side_effect=['{"kind":"polish"}', "今天写完了。"])
        ):
            self.assertIn("润色稿", self.chat("整理一下今天的日记"))
        self.assertEqual(self.rows()["diaries"][0]["body"], "今天  写完了")
        self.chat("确认替换")
        self.assertEqual(self.rows()["diaries"][0]["body"], "今天写完了。")

    def test_natural_task_note_and_clarification(self):
        envelope = "【手账日期 2026-01-17】\n"
        note = "第一次讲清楚了项目。\n  留着这句话。"
        task = dict(title="提交报告", when="", slot="")
        intents = [dict(kind="task", items=[task]), dict(kind="journal", when="今天", day="2099-12-31"),
                   dict(kind="clarify", question="你想记录哪件事？")]
        with patch.dict(os.environ, DEEPSEEK_API_KEY="mock"), patch.object(
            providers, "completion", AsyncMock(side_effect=[json.dumps(i) for i in intents])
        ) as classify:
            rid = str(uuid4())
            self.chat(envelope + "我要提交报告", rid)
            self.chat(envelope + "我要提交报告", rid, True)
            self.chat(envelope + note)
            self.chat("记一下那个")
            self.assertEqual(classify.await_count, 3)
        rows = self.rows()
        self.assertEqual([(t["day"], t["title"]) for t in rows["tasks"]], [("2026-01-17", "提交报告")])
        self.assertEqual([(d["day"], d["body"]) for d in rows["diaries"]], [("2026-01-17", note)])

    def test_task_requires_evidence_for_each_item(self):
        tasks = [dict(title="整理材料", when="明天"), dict(title="替我交费", when="明天")]
        with self.assertRaises(ValueError):
            core.natural_tasks(tasks, "明天整理材料", date.today(), date.today())
        result = core.natural_tasks(tasks[:1], "明天整理材料", date(2026,12,31), date(2026,1,17))
        self.assertEqual(result["write"][1][0]["day"], "2027-01-01")

    def test_unconfigured_web_search(self):
        self.assertIn("无法核实最新资料", self.chat("帮我查一下最新 Python 版本"))

    def test_search_and_stream_with_http_fixture(self):
        self.chat("记日记：只属于我的私人原文")
        seen = []

        def handler(request):
            body = json.loads(request.content)
            seen.append(str(body))
            if request.url.host == "api.tavily.com":
                self.assertEqual(body, {"query": "Python 最新 版本", "max_results": 5})
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "title": "Python releases",
                                "url": "https://www.python.org/downloads/",
                                "content": "版本信息示例",
                            }
                        ]
                    },
                )
            if not body["stream"]:
                return httpx.Response(
                    200,
                    json={"choices": [{"message": {"content": "Python 最新 版本"}}]},
                )
            self.assertIn("版本信息示例", str(body))
            return httpx.Response(
                200,
                text='data: {"choices":[{"delta":{"reasoning_content":"隐藏"}}]}\n\ndata: {"choices":[{"delta":{"content":"版本摘要 [1]"}}]}\n\ndata: [DONE]\n\n',
            )

        client = httpx.AsyncClient

        def factory(**kwargs):
            return client(transport=httpx.MockTransport(handler), **kwargs)

        with patch.dict(
            os.environ, DEEPSEEK_API_KEY="mock", TAVILY_API_KEY="mock"
        ), patch.object(providers.httpx, "AsyncClient", factory):
            answer = self.chat("帮我查一下 Python 最新版本")
        self.assertIn("版本摘要", answer)
        self.assertIn("https://www.python.org/downloads/", answer)
        self.assertNotIn("隐藏", answer)
        self.assertNotIn("私人原文", "".join(seen))
        self.assertEqual(len(seen), 3)

    def test_model_plan_validated_and_committed_only_on_confirmation(self):
        plan = dict(
            kind="plan",
            items=[
                dict(
                    title="写报告", day="2026-12-15", slot="09:00–10:00", deferred=False
                )
            ],
        )
        with patch.dict(os.environ, DEEPSEEK_API_KEY="mock"), patch.object(
            providers, "completion", AsyncMock(return_value=json.dumps(plan))
        ):
            self.assertIn("建议的安排", self.chat("周二上午写报告，排个计划"))
        self.assertFalse(self.rows()["tasks"])
        self.chat("按这个安排")
        self.assertEqual(self.rows()["tasks"][0]["title"], "写报告")

    def test_week_filter_and_single_day_original(self):
        from storage import database
        from datetime import timedelta

        today = date(2026, 12, 13)
        self.chat("记日记：准备面试材料")
        with database() as db:
            db.execute("UPDATE diaries SET day=?", (str(today - timedelta(days=8)),))
        self.assertIn(
            "面试材料", core.local_search("找一下我上周提到的面试准备", today)
        )
        self.assertNotIn("面试材料", core.local_search("我这周写过什么", today))
        self.assertIn("面试材料", core.local_search("查看2026-12-05的日记", today))

    def test_session_isolation_and_invalid_request(self):
        self.chat("明天下午有两小时，要改简历、复习 SQL，先帮我排一下")
        self.sid = self.client.post("/api/sessions").json()["id"]
        self.assertIn("没有待保存", self.chat("按这个安排保存"))
        self.assertFalse(self.rows()["tasks"])
        response = self.client.post(
            "/api/chat",
            json=dict(
                session_id=self.sid, message="你好", request_id=str(uuid4()), history=[]
            ),
        )
        self.assertEqual(response.status_code, 422)

    def test_bad_date_never_overwrites_task(self):
        self.chat("添加任务：下周五交周报")
        before = self.rows()["tasks"]
        self.assertIn("新的具体日期", self.chat("延期任务：交周报到有空的时候"))
        self.assertEqual(before, self.rows()["tasks"])

    def test_stackoverflow_recency_is_not_part_of_query(self):
        async def extract(messages):
            return messages[-1]["content"]

        with patch.dict(os.environ, SEARCH_PROVIDER="stackoverflow", DEEPSEEK_API_KEY="mock"), patch.object(
            providers, "completion", side_effect=extract
        ), patch.object(providers, "search_web", AsyncMock(return_value=[])) as search:
            self.chat("联网搜索：FastAPI 最近有哪些技术提问？")
            search.assert_awaited_once_with("FastAPI")
