"""Permission modes and approval parking. The gateway import uses a temporary NAVIS_DATA."""
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import codex_rpc

SESSION = "de305d54-75b4-431b-adb2-eb6b9e546014"
PROBE = "navis-write-probe.txt"
FORBIDDEN = (
    "bypassPermissions",
    "--dangerously-skip-permissions",
    "danger-full-access",
    "--always-approve",
    "--dangerously-bypass-approvals-and-sandbox",
)


class Pipe:
    def __init__(self):
        self.chunks = []

    def write(self, data):
        self.chunks.append(data)

    def flush(self):
        pass


def control(tool, payload):
    return json.dumps({
        "type": "control_request", "request_id": "private-native-id",
        "request": {"subtype": "can_use_tool", "tool_name": tool, "input": payload},
    })


class Permissions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        spec = importlib.util.spec_from_file_location("perm_gateway", Path(__file__).with_name("gateway.py"))
        self.g = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, NAVIS_DATA=self.root):
            spec.loader.exec_module(self.g)
        self.addCleanup(self.g.db.close)

    def assign(self):
        with patch.object(self.g, "exe", return_value=sys.executable), patch.object(self.g.subprocess, "Popen"):
            return self.g.handle("assign_task", dict(agent="codex", cwd=self.root, message="write the probe"))["task_id"]

    def run_worker(self, task, script, agent):
        path = Path(self.root, "worker_stub.py")
        path.write_text(script, encoding="utf-8")
        self.g.db.execute("UPDATE tasks SET agent=? WHERE id=?", (agent, task))
        with patch.object(self.g, "command", return_value=([sys.executable, str(path)], "")), patch.dict(
                os.environ, NAVIS_TIMEOUT_SECONDS="30", NAVIS_CLAUDE_PROFILE=""):
            self.g.worker(task)

    def connect(self):
        return sqlite3.connect(Path(self.root, "tasks.db"))

    def test_official_modes_omit_bypass_flags(self):
        with patch.object(self.g, "exe", return_value=sys.executable):
            claude, claude_stdin = self.g.command("claude", None, "write the probe")
            grok, grok_stdin = self.g.command("grok-build", None, "write the probe")
            scoped = self.g.command("grok-build", None, "write the probe", cwd="/work/auth")[0]
        self.assertEqual(claude[claude.index("--permission-mode") + 1], "acceptEdits")
        self.assertEqual(claude[claude.index("--permission-prompts") + 1], "host")
        self.assertEqual([claude[i + 1] for i, arg in enumerate(claude) if arg == "--allowedTools"], list(self.g.CLAUDE_ALLOWED))
        self.assertEqual(grok[grok.index("--permission-mode") + 1], "acceptEdits")
        allows = [scoped[i + 1] for i, arg in enumerate(scoped) if arg == "--allow"]
        self.assertEqual(allows[:len(self.g.GROK_ALLOWED)], list(self.g.GROK_ALLOWED))
        self.assertIn("Edit(./**)", allows)
        self.assertIn("Write(./**)", allows)
        self.assertIn("Edit(/work/auth/**)", allows)
        self.assertIn("Write(/work/auth/**)", allows)
        self.assertNotIn("Edit", allows)
        self.assertNotIn("--permission-prompt-tool", claude)
        self.assertEqual(grok_stdin, "")
        self.assertTrue(claude_stdin)
        for arg in (*claude, *grok, *self.g.CLAUDE_ALLOWED, *self.g.GROK_ALLOWED):
            for banned in FORBIDDEN:
                self.assertNotIn(banned, arg)
        pipe = Pipe()
        turn = codex_rpc.Turn(pipe, {"cwd": self.root, "session": None, "prompt": "edit"})
        pipe.chunks.clear()
        turn.consume({"id": 1, "result": {}}, lambda *args: None)
        start = next(json.loads(chunk) for chunk in pipe.chunks if b"thread/start" in chunk)
        self.assertEqual(start["params"]["sandbox"], "workspace-write")
        self.assertEqual(start["params"]["approvalPolicy"], "on-request")
        seen = []
        pipe.chunks.clear()
        turn.consume({"id": 7, "method": "item/fileChange/requestApproval", "params": {"grantRoot": "/outside"}},
                     lambda native, operation, detail: seen.append(operation))
        self.assertEqual(seen, ["item/fileChange/requestApproval"])
        self.assertFalse(pipe.chunks)

    def test_turn_summary_lists_pending_approval(self):
        task = self.assign()
        self.g.db.execute("UPDATE tasks SET state='awaiting_authorization' WHERE id=?", (task,))
        self.g.db.execute("INSERT INTO approvals(key,task,operation,detail) VALUES('pending-key',?,'Write','{}')", (task,))
        summary = self.g.handle("turn_summary", {"task_id": task})
        self.assertEqual(summary["state"], "awaiting_authorization")
        self.assertEqual(summary["pending_approvals"][0]["operation"], "Write")

    def test_in_workspace_write_completes_without_decide(self):
        task = self.assign()
        script = f"""import json, pathlib, sys
sys.stdin.readline()
pathlib.Path({PROBE!r}).write_text("ok", encoding="utf-8")
print(json.dumps({{"type":"result","session_id":{SESSION!r},"result":"wrote"}}), flush=True)
"""
        self.run_worker(task, script, "claude")
        self.assertEqual(self.g.row(task)["state"], "completed")
        self.assertEqual(Path(self.root, PROBE).read_text(encoding="utf-8"), "ok")
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM approvals").fetchone()[0], 0)

    def test_pending_approval_waits_and_no_decide_does_not_write(self):
        task = self.assign()
        script = f"""import json, pathlib, sys
sys.stdin.readline()
print({control("Write", {"file_path": "C:/outside/note.txt", "content": "ordinary"})!r}, flush=True)
response = json.loads(sys.stdin.readline())
if response["response"]["response"]["behavior"] == "allow":
    pathlib.Path({PROBE!r}).write_text("nope", encoding="utf-8")
print(json.dumps({{"type":"result","session_id":{SESSION!r},"is_error":True,"result":"denied"}}), flush=True)
"""
        found = {}

        def observe():
            conn = self.connect()
            try:
                deadline = time.time() + 5
                while time.time() < deadline:
                    state = conn.execute("SELECT state FROM tasks WHERE id=?", (task,)).fetchone()
                    approval = conn.execute("SELECT decision FROM approvals").fetchone()
                    if state and state[0] == "awaiting_authorization" and approval:
                        found["state"] = state[0]
                        found["decision"] = approval[0]
                        found["pending"] = conn.execute(
                            "SELECT key FROM approvals WHERE delivered=0 AND decision IS NULL").fetchone() is not None
                        conn.execute("UPDATE tasks SET cancel=1 WHERE id=?", (task,))
                        conn.commit()
                        return
                    time.sleep(0.02)
            finally:
                conn.close()

        observer = threading.Thread(target=observe)
        observer.start()
        self.run_worker(task, script, "claude")
        observer.join(8)
        self.assertFalse(observer.is_alive())
        self.assertEqual(found.get("state"), "awaiting_authorization")
        self.assertIsNone(found.get("decision"))
        self.assertTrue(found.get("pending"))
        self.assertFalse(Path(self.root, PROBE).exists())
        self.assertNotEqual(self.g.row(task)["state"], "failed")

    def test_decline_does_not_write(self):
        task = self.assign()
        script = f"""import json, pathlib, sys
sys.stdin.readline()
print({control("Write", {"file_path": "C:/outside/note.txt", "content": "ordinary"})!r}, flush=True)
response = json.loads(sys.stdin.readline())
if response["response"]["response"]["behavior"] == "allow":
    pathlib.Path({PROBE!r}).write_text("nope", encoding="utf-8")
print(json.dumps({{"type":"result","session_id":{SESSION!r},"is_error":True,"result":response["response"]["response"]["behavior"]}}), flush=True)
"""

        def decline():
            conn = self.connect()
            try:
                deadline = time.time() + 5
                while time.time() < deadline:
                    row = conn.execute("SELECT key FROM approvals WHERE decision IS NULL").fetchone()
                    if row:
                        conn.execute("UPDATE approvals SET decision='decline' WHERE key=?", (row[0],))
                        conn.commit()
                        return
                    time.sleep(0.02)
            finally:
                conn.close()

        operator = threading.Thread(target=decline)
        operator.start()
        self.run_worker(task, script, "claude")
        operator.join(6)
        self.assertFalse(Path(self.root, PROBE).exists())
        self.assertEqual(tuple(self.g.db.execute("SELECT decision,delivered FROM approvals").fetchone()), ("decline", 1))
        self.assertNotEqual(self.g.row(task)["state"], "completed")

    def test_credential_payload_is_blocked_before_persistence(self):
        task = self.assign()
        script = f"""import json, pathlib, sys
sys.stdin.readline()
print({control("Write", {"file_path": PROBE, "content": "api_key=example-secret-value-99"})!r}, flush=True)
response = json.loads(sys.stdin.readline())
if response["response"]["response"]["behavior"] == "allow":
    pathlib.Path({PROBE!r}).write_text("nope", encoding="utf-8")
print(json.dumps({{"type":"result","session_id":{SESSION!r},"is_error":True,"result":response["response"]["response"]["behavior"]}}), flush=True)
"""
        self.run_worker(task, script, "claude")
        self.assertFalse(Path(self.root, PROBE).exists())
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM approvals").fetchone()[0], 0)
        bodies = [row[0] for row in self.g.db.execute("SELECT body FROM events WHERE kind='permissions'")]
        self.assertIn("Sensitive tool input declined before persistence", bodies)
        self.assertNotEqual(self.g.row(task)["state"], "completed")

    def test_denial_without_host_request_is_failed_not_waiting(self):
        task = self.assign()
        script = f"""import json, sys
sys.stdin.readline()
print(json.dumps({{"type":"result","session_id":{SESSION!r},"result":"not granted",
    "permission_denials":[{{"tool_name":"Write","path":{PROBE!r}}}]}}), flush=True)
"""
        self.run_worker(task, script, "claude")
        self.assertEqual(self.g.row(task)["state"], "failed")
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM approvals").fetchone()[0], 0)
        self.assertFalse(Path(self.root, PROBE).exists())
        errors = [row[0] for row in self.g.db.execute("SELECT body FROM events WHERE kind='error'")]
        self.assertIn(self.g.CLAUDE_UNPARKED, errors)

    def test_grok_block_fails_closed_with_a_clear_reason(self):
        task = self.assign()
        script = f"""import json
print(json.dumps({{"type":"user","message":{{"content":[{{"type":"tool_result","is_error":True,
    "content":"Auto mode blocked this action"}}]}}}}), flush=True)
print(json.dumps({{"type":"result","session_id":{SESSION!r},"is_error":False,"result":"stopped"}}), flush=True)
"""
        self.run_worker(task, script, "grok-build")
        self.assertEqual(self.g.row(task)["state"], "failed")
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM approvals").fetchone()[0], 0)
        errors = [row[0] for row in self.g.db.execute("SELECT body FROM events WHERE kind='error'")]
        self.assertTrue(any("no permission-request event" in body for body in errors))

    def test_grok_headless_write_refusal_fails_closed(self):
        task = self.assign()
        script = f"""import json, sys
print("permission required: Write C:/work/navis-grok-probe.txt was not run, as a headless run cannot ask for approval", file=sys.stderr, flush=True)
print(json.dumps({{"type":"result","session_id":{SESSION!r},"is_error":False,"result":"cancelled"}}), flush=True)
"""
        self.run_worker(task, script, "grok-build")
        self.assertEqual(self.g.row(task)["state"], "failed")
        self.assertEqual(self.g.db.execute("SELECT count(*) FROM approvals").fetchone()[0], 0)
        self.assertFalse(Path(self.root, PROBE).exists())
        errors = [row[0] for row in self.g.db.execute("SELECT body FROM events WHERE kind='error'")]
        self.assertIn(self.g.GROK_UNPARKED, errors)

    def test_codex_config_load_failure_is_named(self):
        self.assertEqual(self.g.refusal_message("codex", r"failed to load configuration: D:\dummy\.codex\config.toml:1:16: unknown variant"), self.g.CODEX_CONFIG)
        self.assertIsNone(self.g.refusal_message("claude", "failed to load configuration: config.toml"))
        task = self.assign()
        script = r"""import sys
print(r"failed to load configuration: D:\dummy\.codex\config.toml:1:16: unknown variant", file=sys.stderr, flush=True)
"""
        self.run_worker(task, script, "codex")
        errors = [row[0] for row in self.g.db.execute("SELECT body FROM events WHERE kind='error'")]
        self.assertIn(self.g.CODEX_CONFIG, errors)

    def test_review_receives_origin_materials_without_write_grant(self):
        origin = Path(self.root, "work-grok")
        reviewer = Path(self.root, "work-codex")
        origin.mkdir()
        reviewer.mkdir()
        (origin / "navis-grok-probe.txt").write_text("ACCEPT2-MARKER-GROK", encoding="utf-8")
        (origin / ".env").write_text("api_key=should-not-appear", encoding="utf-8")
        outside = Path(self.root, "secret.txt")
        outside.write_text("OUTSIDE-SECRET", encoding="utf-8")
        linked = False
        try:
            (origin / "link.txt").symlink_to(outside)
            linked = True
        except OSError:
            linked = False
        with patch.object(self.g, "exe", return_value=sys.executable), patch.object(self.g.subprocess, "Popen"):
            source = self.g.handle("assign_task", dict(agent="grok-build", cwd=str(origin), message="create the probe"))["task_id"]
            self.g.db.execute("UPDATE tasks SET state='completed' WHERE id=?", (source,))
            self.g.db.execute("INSERT INTO events(id,kind,body,at) VALUES(?,?,?,?)", (source, "reply", "created", time.time()))
            review = self.g.handle("assign_task", dict(agent="claude", cwd=str(reviewer), message="review the delivery", review_of=source))["task_id"]
        prompt = self.g.row(review)["prompt"]
        self.assertIn(str(origin.resolve()), prompt)
        self.assertIn("navis-grok-probe.txt", prompt)
        self.assertIn("ACCEPT2-MARKER-GROK", prompt)
        self.assertIn("writing there is not authorized", prompt)
        self.assertNotIn("should-not-appear", prompt)
        if linked:
            self.assertNotIn("OUTSIDE-SECRET", prompt)
        self.assertNotEqual(self.g.row(review)["cwd"], self.g.row(source)["cwd"])
        self.assertEqual(list(reviewer.iterdir()), [])
        with patch.object(self.g, "exe", return_value=sys.executable):
            claude, _ = self.g.command("claude", None, prompt, str(reviewer))
            grok, _ = self.g.command("grok-build", None, prompt, str(reviewer))
        self.assertNotIn("--add-dir", claude)
        allows = [grok[i + 1] for i, arg in enumerate(grok) if arg == "--allow"]
        self.assertFalse(any(str(origin.resolve()) in rule for rule in allows))
        self.assertTrue(any(str(reviewer.resolve()) in rule for rule in allows))


if __name__ == "__main__":
    unittest.main()
