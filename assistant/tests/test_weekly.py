import asyncio
import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import journal
import providers
import weekly
from main import app
from storage import database, initialize, ZONE


class SundayReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, DAYNOTE_DB=str(Path(tmp.name) / "reports.db"), DEEPSEEK_API_KEY="fixture")
        env.start()
        self.addCleanup(env.stop)
        clock = patch.object(weekly, "now", return_value="2026-12-28T09:00:00+08:00")
        clock.start()
        self.addCleanup(clock.stop)
        initialize()
        journal.prepare()
        with database() as db:
            db.execute("INSERT INTO sessions VALUES('initial','新对话',NULL,'2026-12-09T17:00:00+08:00')")
            db.execute("INSERT INTO diaries(day,body,created) VALUES('2026-12-10','写完第一章','2026-12-10')")
            db.execute("INSERT INTO diaries(day,body,created) VALUES('2026-12-08','回填的旧笔记','2026-12-10')")
        weekly.prepare()
        self.client = TestClient(app)  # Run due checks explicitly with a simulated Shanghai clock.
        self.addCleanup(self.client.close)

    def tick(self, value):
        asyncio.run(weekly.publish_due(datetime.fromisoformat(value).replace(tzinfo=ZONE)))

    def test_first_sunday_archive_and_missed_weeks(self):
        with patch.object(providers, "completion", AsyncMock(return_value="写完第一章。")) as model:
            self.tick("2026-12-13T20:59")
            model.assert_not_awaited()
            self.tick("2026-12-13T21:00")
            self.tick("2026-12-13T21:15")
            model.assert_awaited_once()
            self.assertNotIn("回填的旧笔记", model.await_args.args[0][1]["content"])
            with database() as db:
                db.execute("DELETE FROM sessions")
            weekly.prepare()
            self.tick("2026-12-28T09:00")
            with database() as db:
                periods = list(map(tuple, db.execute("SELECT start,end FROM weekly_reports ORDER BY end")))
            self.assertEqual(periods, [("2026-12-09","2026-12-13"), ("2026-12-14","2026-12-20"), ("2026-12-21","2026-12-27")])
        status = self.client.get("/api/weekly-review?day=2026-12-10").json()
        self.assertEqual(status["first"], "2026-12-09")
        self.assertFalse(status["report"]["seen"])
        self.assertEqual(status["report"]["summary"], "写完第一章。")
        self.assertEqual(len(status["report"]["sources"]), 1)
        self.assertEqual(self.client.post("/api/weekly-reports/2026-12-13/seen").status_code, 204)
        self.assertTrue(self.client.get("/api/weekly-review?day=2026-12-10").json()["report"]["seen"])

    def test_retry_failed_report_and_sunday_first_use(self):
        self.assertEqual(weekly.week_bounds(date(2026,12,13),date(2026,12,13)),(date(2026,12,13),)*2)
        with patch.object(providers, "completion", AsyncMock(side_effect=[RuntimeError(), "归档正文"])):
            from fastapi import HTTPException
            with self.assertRaises(HTTPException):
                self.tick("2026-12-13T21:00")
            with database() as db:
                self.assertEqual(db.execute("SELECT count(*) FROM weekly_reports").fetchone()[0], 0)
            self.tick("2026-12-14T08:00")
            self.assertEqual(self.client.get("/api/weekly-review?day=2026-12-13").json()["report"]["summary"], "归档正文")
