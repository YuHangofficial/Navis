"""Kill and restart real Pi RPC processes around outbox delivery."""
import json
import os
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parent
CLI = ROOT / "node_modules/@earendil-works/pi-coding-agent/dist/bundle/cli.js"


def wait_for(check):
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.1)
    raise AssertionError(f"Timed out waiting for {check.__name__}")


class NotificationRecovery(unittest.TestCase):
    def test_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            session = directory / "session.jsonl"
            env = {**os.environ, "NAVIS_DATA": tmp, "PI_CODING_AGENT_DIR": tmp}
            (directory / "models.json").write_text(json.dumps({"providers": {"fixture": {
                "baseUrl": "http://127.0.0.1:1/v1", "api": "openai-completions",
                "apiKey": "fixture", "models": [{"id": "fixture", "name": "Offline fixture"}]
            }}}))
            subprocess.run([sys.executable, ROOT / "gateway.py", "notices"], input=b"{}",
                           env=env, check=True, capture_output=True)

            @contextmanager
            def pi():
                with subprocess.Popen(["node", CLI, "--model", "fixture/fixture", "--mode", "rpc", "--session", session,
                                       "-e", ROOT / "navis.mjs", "--offline"],
                                      cwd=tmp, env=env, stdin=subprocess.PIPE,
                                      stdout=subprocess.DEVNULL) as proc:
                    try:
                        yield proc
                    finally:
                        proc.kill()
                        proc.wait(timeout=10)

            def receipts():
                if not session.exists():
                    return []
                return [entry for line in session.read_text(encoding="utf8").splitlines()
                        if (entry := json.loads(line)).get("customType") == "navis-status"]

            with closing(sqlite3.connect(directory / "tasks.db", isolation_level=None)) as db:
                db.execute("INSERT INTO tasks(id,agent,state) VALUES('recover','codex','completed')")
                def acknowledged():
                    return db.execute("SELECT acknowledged FROM outbox WHERE state='completed'").fetchone()[0]

                with pi():  # Crash before consumption.
                    self.assertFalse(acknowledged())
                db.execute("""CREATE TRIGGER hold_ack BEFORE UPDATE OF acknowledged ON outbox WHEN OLD.state='completed'
                              BEGIN SELECT RAISE(ABORT, 'test holds ack'); END""")
                with pi():  # Crash after durable delivery but before acknowledgement.
                    wait_for(receipts)
                    self.assertFalse(acknowledged())
                db.execute("DROP TRIGGER hold_ack")
                with pi():
                    wait_for(acknowledged)
                self.assertEqual([json.loads(e["content"])["id"] for e in receipts()], ["recover"])


if __name__ == "__main__":
    unittest.main()

