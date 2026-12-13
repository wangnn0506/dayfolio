"""Run the browser acceptance checks against an isolated SQLite database."""

import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = dict(
        os.environ,
        DAYNOTE_DB=str(Path(tmp) / "test.sqlite3"),
        TEST_URL=url,
        DEEPSEEK_API_KEY="",
        TAVILY_API_KEY="",
        SEARCH_PROVIDER="stackoverflow" if os.getenv("LIVE_SEARCH") == "1" else "",
    )
    if any(os.getenv(key) == "1" for key in ("LIVE_INTENT", "LIVE_WEEK", "LIVE_SUNDAY")):
        from dotenv import dotenv_values
        credentials = dotenv_values(ROOT / ".env")
        for key in ("DEEPSEEK_API_KEY", "DEEPSEEK_MODEL"):
            value = os.getenv(key) or credentials.get(key)
            if value:
                env[key] = value
        if not env["DEEPSEEK_API_KEY"]:
            raise RuntimeError("Live model tests require DEEPSEEK_API_KEY")
    if os.getenv("LIVE_SUNDAY") == "1":
        import asyncio
        from datetime import datetime, timedelta
        from unittest.mock import patch
        sys.path.insert(0, str(ROOT))
        with patch.dict(os.environ, env):
            import journal, weekly
            from storage import database, initialize, ZONE
            at = datetime.now(ZONE)
            today = at.date()
            sunday = today - timedelta(days=(today.weekday()+1) % 7)
            if sunday == today and at.hour < weekly.DELIVERY_HOUR:
                sunday -= timedelta(days=7)
            first = sunday - timedelta(days=4)
            initialize()
            journal.prepare()
            with database() as db:
                db.execute("INSERT INTO diaries(day,body,created) VALUES(?,?,?)",
                           (str(first), "我把周报里的例子换成了实际数据。", str(first)))
                db.execute("INSERT INTO tasks(day,title,done,created) VALUES(?,?,1,?)",
                           (str(first), "校对周报", str(first)))
                db.execute("UPDATE tasks SET completed_day=?", (str(sunday),))
            weekly.prepare()
            deadline = datetime.combine(sunday, datetime.min.time(), tzinfo=ZONE).replace(hour=21)
            asyncio.run(weekly.publish_due(deadline))
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--port", str(port)],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            if server.poll() is not None:
                raise RuntimeError("test server exited")
            try:
                with urlopen(url + "/api/status", timeout=1):
                    break
            except OSError:
                time.sleep(0.1)
        subprocess.run(["node", "tests/browser.cjs"], cwd=ROOT, env=env, check=True)
    finally:
        server.terminate()
        server.wait(timeout=10)
