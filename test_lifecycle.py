"""Lifecycle regression tests. Every gateway connection uses a fresh temporary DB."""
import importlib.util
import json
import sqlite3
import threading
import time
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        spec = importlib.util.spec_from_file_location("isolated_gateway", Path(__file__).with_name("gateway.py"))
        self.g = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, NAVIS_DATA=self.root):
            spec.loader.exec_module(self.g)
        self.addCleanup(self.g.db.close)

    def assign(self, parents=()):
        with patch.object(self.g, "exe", return_value=sys.executable), patch.object(self.g.subprocess, "Popen"):
            return self.g.handle("assign_task", dict(agent="codex", cwd=self.root, message="test",
                                                     depends_on=list(parents)))["task_id"]

    def cancel(self, task):
        return self.g.handle("cancel_task", {"task_id": task})["cancellation_requested"]

    def test_cancel_before_claim(self):
        task = self.assign()
        self.assertTrue(self.cancel(task))
        self.assertFalse(self.g.claim_worker(task))
        self.assertEqual(self.g.row(task)["state"], "cancelled")

    def test_cancel_wins_pending_completion_and_approval(self):
        task = self.assign()
        self.assertTrue(self.g.claim_worker(task))
        self.g.db.execute("UPDATE tasks SET state='awaiting_authorization' WHERE id=?", (task,))
        self.g.db.execute("INSERT INTO approvals(key,task) VALUES('key',?)", (task,))
        self.assertTrue(self.cancel(task))
        self.assertFalse(self.g.handle("decide", dict(key="key", decision="accept"))["recorded"])
        self.g.finish(task, "completed")
        self.assertEqual(self.g.row(task)["state"], "cancelled")
        self.assertEqual(self.g.db.execute("SELECT delivered FROM approvals").fetchone()[0], -1)

    def test_completion_wins_and_releases_child(self):
        parent = self.assign()
        child = self.assign([parent])
        self.g.finish(parent, "completed")
        self.assertFalse(self.cancel(parent))
        self.assertTrue(self.g.claim_worker(child))
        self.assertFalse(self.g.claim_worker(child))

    def test_dependency_failure_propagates(self):
        parent = self.assign()
        child = self.assign([parent])
        grandchild = self.assign([child])
        self.cancel(parent)
        for task in (child, grandchild):
            self.assertFalse(self.g.claim_worker(task))
            self.assertEqual(self.g.row(task)["state"], "failed")

    def test_invalid_dependency_rolls_back(self):
        with self.assertRaises(ValueError):
            self.assign(["absent"])
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM tasks").fetchone()[0], 0)
        self.assign()

    def test_notice_redelivery_and_ownership(self):
        self.assign()
        notices = lambda owner: self.g.handle("notices", {"consumer": owner})
        seq = notices("a")[0]["seq"]
        self.assertEqual(notices("b"), [])
        self.assertFalse(self.g.handle("ack", dict(seq=seq, consumer="b")))
        self.g.db.execute("UPDATE notice_claims SET expires=0")
        self.assertEqual(notices("b")[0]["seq"], seq)
        self.assertTrue(self.g.handle("ack", dict(seq=seq, consumer="b")))
        self.assertEqual(notices("a"), [])

    def test_worker_stream_approval_and_completion(self):
        task = self.assign()
        self.g.db.execute("UPDATE tasks SET agent='claude' WHERE id=?", (task,))
        script = Path(self.root, "stream.py")
        script.write_text("""import json, sys
input()
print(json.dumps({"type":"control_request","request_id":"private-native-id",
    "request":{"subtype":"can_use_tool","tool_name":"Read","input":{"path":"example"}}}), flush=True)
response = json.loads(input())["response"]
assert response["request_id"] == "private-native-id"
assert response["response"]["behavior"] == "allow"
print(json.dumps({"type":"result","session_id":"de305d54-75b4-431b-adb2-eb6b9e546014","result":"done"}))
""")
        decisions = []
        def approve():
            conn = sqlite3.connect(Path(self.root, "tasks.db"))
            try:
                for _ in range(200):
                    record = conn.execute("SELECT key,native FROM approvals").fetchone()
                    if record:
                        decisions.append(record[1])
                        conn.execute("UPDATE approvals SET decision='accept' WHERE key=?", (record[0],))
                        conn.commit()
                        return
                    time.sleep(.025)
            finally:
                conn.close()

        operator = threading.Thread(target=approve)
        operator.start()
        try:
            with patch.object(self.g, "command", return_value=([sys.executable, str(script)], "")), patch.dict(
                    os.environ, NAVIS_TIMEOUT_SECONDS="8", NAVIS_CLAUDE_PROFILE=""):
                self.g.worker(task)
        finally:
            operator.join()
        self.assertEqual(decisions, [""])
        self.assertEqual(self.g.row(task)["state"], "completed")
        self.assertEqual(self.g.db.execute("SELECT delivered FROM approvals").fetchone()[0], 1)

    def test_session_rejection_omits_input(self):
        with self.assertRaisesRegex(ValueError, "^Invalid native session ID$"):
            self.g.session_id("secret-input")


if __name__ == "__main__":
    unittest.main()
