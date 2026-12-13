"""Opt-in live public API smoke test; uses a disposable database and no personal data."""

import json
import os
import tempfile
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from main import app

with tempfile.TemporaryDirectory() as tmp, patch.dict(
    os.environ,
    DAYNOTE_DB=str(Path(tmp) / "live.db"),
    DEEPSEEK_API_KEY="",
    SEARCH_PROVIDER="stackoverflow",
):
    with TestClient(app) as client:
        session = client.post("/api/sessions").json()["id"]
        reply = client.post(
            "/api/chat",
            json=dict(
                session_id=session,
                message="联网搜索：FastAPI 最近有什么技术问题",
                request_id=str(uuid4()),
            ),
        )
        events = [
            json.loads(line[6:])
            for line in reply.text.splitlines()
            if line.startswith("data: ")
        ]
        answer = "".join(e.get("delta", "") for e in events)
        assert (
            events[-1]["status"] == "done"
            and "https://stackoverflow.com/questions/" in answer
        ), answer
        print(answer)
