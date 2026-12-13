import json
from pathlib import Path
import os
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from main import app
import journal

class SharedJournalTests(TestCase):
    def test_import_and_cross_view_edits(self):
        with TemporaryDirectory() as tmp:
            legacy=Path(tmp)/"days.json"
            uid=str(uuid4())
            day="2026-12-13"
            group={"tasks":[{"id":uid,"name":"手账待办","done":False}],
                   "notes":[{"id":str(uuid4()),"name":"旧标题","body":"原文\n第二段"}],
                   "meals":[{"id":str(uuid4()),"name":"番茄面","meal":"午餐","body":"配方"}]}
            original=json.dumps({day:group},ensure_ascii=False)
            legacy.write_text(original)
            with patch.dict(os.environ,DAYNOTE_DB=str(Path(tmp)/"shared.db"),DAYFOLIO_LEGACY_JSON=str(legacy)), TestClient(app) as api:
                journal.prepare()
                base=api.get("/api/journal").json()
                self.assertEqual(base["days"][day],group)
                records=api.get("/api/records").json()
                self.assertEqual(len(records["tasks"]),1)
                self.assertEqual(records["diaries"][0]["body"],"原文\n第二段")
                task=records["tasks"][0]
                api.patch("/api/records/tasks/"+str(task["id"]),json={"done":True})
                self.assertEqual(api.put("/api/journal",json=base).status_code,409)
                updated=api.get("/api/journal").json()
                self.assertTrue(updated["days"][day]["tasks"][0]["done"])
                updated["days"][day]["notes"][0]["body"]="编辑后的正文"
                self.assertEqual(api.put("/api/journal",json=updated).status_code,200)
                self.assertEqual(api.get("/api/records").json()["diaries"][0]["body"],"编辑后的正文")
                self.assertEqual(legacy.read_text(),original)
