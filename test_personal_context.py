"""Personal Context client tests. No live service and no user database."""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from personal_context import (
    ACCEPTED, AGENT_LABEL, BRIEFING_PROFILE_MAX_CHARS, PROTOCOL, TASK_PROFILE_MAX_CHARS,
    Client, Config, PersonalContextError, agent_path, attach_excerpt, build_report,
    claim_packet, guard_data_dir, load_config, mcp_call, mcp_command, parse_tool_result,
    rest_call, submit_reports,
)
from privacy import clean


TOKEN = "pcp_synthetic_test_value_123456"
GOAL = "把司南接到个人上下文，只保留长期目标"
OTHER = "界面语言维持中文"
DISPUTED = "DISPUTED-FACT-MARKER"


class Contract(unittest.TestCase):
    def test_fourteen_methods_and_no_project_memory(self):
        self.assertEqual(len(ACCEPTED), 14)
        self.assertIn("context_submit_memory_reports", ACCEPTED)
        self.assertIn("context_record_observations", ACCEPTED)
        joined = " ".join(ACCEPTED)
        self.assertNotIn("project", joined)
        self.assertNotIn("navis", ACCEPTED)
        self.assertEqual(agent_path("context_get_profile"), "/agent/context_get_profile")
        called = []

        def transport(method, arguments):
            called.append((method, arguments))
            return {"ok": True}

        client = Client(transport)
        samples = {
            "context_get_capabilities": {},
            "context_get_profile": {"max_chars": 100, "history": False},
            "context_record_observations": {"entries": [{"content": "x"}], "idempotency_key": "a"},
            "context_get_update_status": {},
            "context_acknowledge_review": {},
            "context_request_removal": {"identifier": "i", "reason": "r", "expected_version": 1, "idempotency_key": "k"},
            "context_submit_memory_reports": {"report": {}, "idempotency_key": "k"},
            "bus_list_sources": {},
            "bus_search": {"query": "q"},
            "bus_get_item": {"identifier": "i"},
            "bus_get_thread": {"identifier": "i"},
            "bus_get_bundle": {"ids": ["i"]},
            "bus_get_changes": {},
            "decision_claim_packet": {"share_id": "s"},
        }
        for name, arguments in samples.items():
            client.call(name, arguments)
        self.assertEqual([name for name, _ in called], list(samples))
        with self.assertRaises(PersonalContextError):
            client.call("project_handoff")
        source = Path(__file__).with_name("personal_context.py").read_text(encoding="utf-8")
        self.assertNotIn('"/api/', source)
        self.assertNotIn("connect-preview", source)
        self.assertNotIn("memory.sqlite3", source)

    def test_bulk_reads_are_refused(self):
        def boom(*_args):
            raise AssertionError("transport called")

        client = Client(boom)
        with self.assertRaises(PersonalContextError):
            client.call("context_get_profile", {"max_chars": 48000, "history": True})
        with self.assertRaises(PersonalContextError):
            client.call("bus_search", {"query": "mail", "include_body": True})

    def test_config_rejects_navis_principal_and_preview_dir(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaises(PersonalContextError) as caught:
                load_config({"NAVIS_PAC_TRANSPORT": "mcp", "NAVIS_PAC_PRINCIPAL": "navis",
                             "NAVIS_PAC_DATA_DIR": str(root / "data")}, root=root)
            self.assertFalse(TOKEN in str(caught.exception))
            with self.assertRaises(PersonalContextError):
                guard_data_dir(str(root / "PersonalAIContextPreview"))
            source = root / "tree"
            (source / "pac").mkdir(parents=True)
            (source / "main.py").write_text("# empty\n", encoding="utf-8")
            with self.assertRaises(PersonalContextError):
                guard_data_dir(str(source))
            data = root / "pac-data"
            data.mkdir()
            key = data / "client.key"
            key.write_text(TOKEN + "\n", encoding="utf-8")
            config = Config("mcp", str(data), sys.executable, str(root / "main.py"), str(key), principal="codex")
            argv = mcp_command(config)
            self.assertEqual(argv, [
                sys.executable, str(root / "main.py"), "--data-dir", str(data), "mcp", "--key-file", str(key)])
            self.assertFalse(TOKEN in " ".join(argv))
            self.assertNotIn("bearer", repr(config).lower())

    def test_secret_prefix_is_redacted(self):
        self.assertFalse(TOKEN in clean("seen " + TOKEN))


class Rest(unittest.TestCase):
    def test_loopback_post_and_secret_not_in_errors(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                seen.append({
                    "path": self.path, "host": self.headers.get("Host"),
                    "auth": self.headers.get("Authorization"), "body": body,
                    "origin": self.headers.get("Origin"),
                })
                if self.path.endswith("/context_get_capabilities"):
                    payload = {"version": "0.2.0a1", "profile_allowed": True, "can_write": False,
                               "categories": ["profile.goals"]}
                    status = 200
                else:
                    payload = {"error": "rejected " + (self.headers.get("Authorization") or ""), "code": "FORBIDDEN"}
                    status = 403
                raw = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, fmt, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        base = f"http://127.0.0.1:{server.server_address[1]}"
        result = rest_call(base, TOKEN, "context_get_capabilities", {})
        self.assertEqual(result["version"], "0.2.0a1")
        self.assertEqual(seen[0]["path"], "/agent/context_get_capabilities")
        self.assertTrue(seen[0]["host"].startswith("127.0.0.1:"))
        self.assertIsNone(seen[0]["origin"])
        self.assertEqual(seen[0]["auth"], "Bearer " + TOKEN)
        self.assertFalse(TOKEN in seen[0]["body"].decode())
        with self.assertRaises(PersonalContextError) as caught:
            rest_call(base, TOKEN, "context_get_update_status", {})
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertFalse(TOKEN in str(caught.exception))
        self.assertFalse("Bearer" in str(caught.exception))
        with self.assertRaises(PersonalContextError):
            rest_call("http://localhost:9", TOKEN, "context_get_capabilities", {})
        with self.assertRaises(PersonalContextError):
            rest_call("http://example.com", TOKEN, "context_get_capabilities", {})


class Mcp(unittest.TestCase):
    def test_stdio_roundtrip(self):
        with tempfile.TemporaryDirectory() as temp:
            script = Path(temp) / "fake_mcp.py"
            script.write_text("""
import json, sys
def send(obj):
    sys.stdout.write(json.dumps(obj) + "\\n")
    sys.stdout.flush()
for line in sys.stdin:
    msg = json.loads(line)
    if msg.get("method") == "initialize":
        send({"jsonrpc":"2.0","id":msg["id"],"result":{"protocolVersion":"2024-11-05",
              "capabilities":{},"serverInfo":{"name":"personal-context","version":"0.2.0a1"}}})
    elif msg.get("method") == "tools/call":
        payload = {"method": msg["params"]["name"], "arguments": msg["params"].get("arguments") or {}}
        send({"jsonrpc":"2.0","id":msg["id"],"result":{"content":[{"type":"text","text":json.dumps(payload)}],
              "structuredContent": payload, "isError": False}})
""", encoding="utf-8")
            result = mcp_call([sys.executable, str(script)], "context_get_capabilities", {}, timeout=10)
        self.assertEqual(result["method"], "context_get_capabilities")
        self.assertEqual(result["arguments"], {})
        with self.assertRaises(PersonalContextError):
            parse_tool_result({"isError": True, "content": [{"type": "text", "text": "个人上下文拒绝了这次调用"}]})


def profile_transport(calls):
    def transport(method, arguments):
        calls.append((method, dict(arguments)))
        if method == "context_get_capabilities":
            return {"version": "0.2.0a1", "profile_allowed": True, "can_write": True,
                    "categories": ["profile.goals", "profile.language"]}
        if method == "context_get_profile":
            return {"revision": "rev-1", "truncated": False, "read_mode": "local_profile", "items": [
                {"id": "g1", "version": 2, "fact_key": "profile.goals", "content": GOAL,
                 "current_state": "current", "trust": "user_confirmed", "source": "owner", "evidence": "主人说过"},
                {"id": "l1", "version": 1, "fact_key": "profile.language", "content": OTHER,
                 "current_state": "current", "trust": "user_confirmed", "source": "owner"},
                {"id": "d1", "version": 3, "fact_key": "profile.goals", "content": DISPUTED,
                 "current_state": "disputed", "trust": "user_confirmed", "source": "owner"},
                {"id": "h1", "version": 1, "fact_key": "profile.goals", "content": "历史长远目标",
                 "current_state": "historical", "trust": "user_confirmed", "source": "owner"},
                {"id": "o1", "version": 1, "content": "一条观察", "current_state": "observation",
                 "trust": "agent_recorded_data", "source": "codex"},
            ]}
        raise AssertionError(method)
    return transport


class ReadsAndSubmits(unittest.TestCase):
    def test_task_excerpt_keeps_current_overlap_only(self):
        calls = []
        message, note = attach_excerpt("请整理长远目标", transport=profile_transport(calls))
        self.assertEqual([name for name, _ in calls], ["context_get_capabilities", "context_get_profile"])
        self.assertEqual(calls[1][1], {"max_chars": TASK_PROFILE_MAX_CHARS, "history": False})
        self.assertIn(GOAL, message)
        self.assertIn("id g1", message)
        self.assertIn("version 2", message)
        self.assertNotIn(OTHER, message)
        self.assertNotIn(DISPUTED, message)
        self.assertNotIn("历史长远目标", message)
        self.assertNotIn("一条观察", message)
        self.assertEqual(note["status"], "attached")
        self.assertEqual(note["provenance"][0]["id"], "g1")
        self.assertNotIn("content", note["provenance"][0])
        self.assertFalse(GOAL in json.dumps(note["provenance"]))

    def test_submit_stops_on_pending_and_failure_is_soft(self):
        calls = []

        def transport(method, arguments):
            calls.append((method, arguments))
            self.assertNotEqual(method, "context_record_observations")
            report = arguments["report"]
            self.assertEqual(report["protocol"], PROTOCOL)
            self.assertEqual(report["version"], 1)
            self.assertEqual(report["agent"]["name"], AGENT_LABEL)
            return {"status": "pending", "batch_id": "batch-1", "accepted": 1, "agent": "navis"}

        first = submit_reports([{
            "operation": "create", "category": "profile.goals", "content": "记住长期目标",
            "evidence": "用户说请记住", "reason": "稳定目标",
        }], session="task-1", transport=transport)
        second = submit_reports([{
            "operation": "create", "category": "profile.goals", "content": "记住长期目标",
            "evidence": "用户说请记住", "reason": "稳定目标",
        }], session="task-1", transport=transport)
        self.assertFalse(first["saved"])
        self.assertFalse(first["official_memory_changed"])
        self.assertEqual(first["status"], "pending")
        self.assertNotEqual(calls[0][1]["idempotency_key"], calls[1][1]["idempotency_key"])
        skipped = submit_reports([], transport=lambda *_: (_ for _ in ()).throw(AssertionError("called")))
        self.assertTrue(skipped["skipped"])
        self.assertFalse(skipped["saved"])
        too_many = submit_reports([{"operation": "create"}] * 3, transport=lambda *_: {} )
        self.assertFalse(too_many["submitted"])
        self.assertFalse(too_many["saved"])
        failed = submit_reports([{
            "operation": "create", "category": "profile.goals", "content": "记住",
            "evidence": "用户说请记住", "reason": "稳定目标",
        }], transport=lambda *_: (_ for _ in ()).throw(PersonalContextError("服务没启动")))
        self.assertFalse(failed["submitted"])
        self.assertIn("记忆没能提交", failed["message"])
        secret = submit_reports([{
            "operation": "create", "category": "profile.goals", "content": TOKEN,
            "evidence": "用户说请记住", "reason": "稳定目标",
        }], transport=lambda *_: (_ for _ in ()).throw(AssertionError("called")))
        self.assertFalse(secret["submitted"])
        self.assertFalse(TOKEN in secret["message"])

    def test_conflict_retries_once_with_a_new_key(self):
        calls = []

        def transport(method, arguments):
            calls.append((method, json.loads(json.dumps(arguments))))
            if method == "context_get_profile":
                self.assertFalse(arguments["history"])
                self.assertLessEqual(arguments["max_chars"], TASK_PROFILE_MAX_CHARS)
                return {"items": [{"id": "g1", "version": 2, "current_state": "current",
                                   "fact_key": "profile.goals", "content": GOAL}]}
            version = arguments["report"]["reports"][0]["target"]["version"]
            if version == 1:
                raise PersonalContextError("你读到的是第 2 版", code="CONFLICT")
            return {"status": "pending", "batch_id": "batch-2", "accepted": 1}
        result = submit_reports([{
            "operation": "update", "category": "profile.goals", "content": "更新后的目标",
            "evidence": "用户纠正了说法", "reason": "原来的目标已变",
            "target": {"id": "g1", "version": 1},
        }], transport=transport)
        self.assertEqual(result["status"], "pending")
        self.assertFalse(result["saved"])
        submits = [item for item in calls if item[0] == "context_submit_memory_reports"]
        self.assertEqual(len(submits), 2)
        self.assertNotEqual(submits[0][1]["idempotency_key"], submits[1][1]["idempotency_key"])
        self.assertEqual(submits[1][1]["report"]["reports"][0]["target"]["version"], 2)
        self.assertTrue(uuid.UUID(submits[0][1]["idempotency_key"]))

    def test_claim_checks_sha_and_drops_invalidated_body(self):
        packet = '{"kind":"personal-context-decision-packet","version":1}'
        digest = hashlib.sha256(packet.encode()).hexdigest()

        def transport(method, arguments):
            self.assertEqual(method, "decision_claim_packet")
            self.assertEqual(set(arguments), {"share_id"})
            return {"status": "delivered", "packet": packet, "sha256": digest, "share_id": arguments["share_id"]}

        claimed = claim_packet("share-1", transport=transport)
        self.assertEqual(claimed["packet"], packet)
        self.assertFalse(claimed["saved"])

        def invalidated(method, arguments):
            return {"status": "invalidated", "reason": "画像已变化", "packet": "SHOULD-NOT-LEAK"}

        denied = claim_packet("share-1", transport=invalidated)
        self.assertEqual(denied["status"], "invalidated")
        self.assertNotIn("packet", denied)
        self.assertFalse("SHOULD-NOT-LEAK" in json.dumps(denied))

        def mismatch(method, arguments):
            return {"status": "delivered", "packet": packet, "sha256": "0" * 64, "share_id": "share-1"}

        rejected = claim_packet("share-1", transport=mismatch)
        self.assertEqual(rejected["status"], "rejected")
        self.assertNotIn("packet", rejected)
        self.assertIsNone(build_report([{
            "operation": "create", "category": "长远想做什么", "content": "一个目标",
            "evidence": "用户明确要求记住", "reason": "长期目标",
        }]).get("reports")[0].get("target"))


def isolated_gateway(test):
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    spec = importlib.util.spec_from_file_location("isolated_gateway_pac", Path(__file__).with_name("gateway.py"))
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, {"NAVIS_DATA": tmp.name}):
        spec.loader.exec_module(module)
    test.addCleanup(module.db.close)
    return module, tmp.name


class Assign(unittest.TestCase):
    def test_excerpt_is_not_a_second_store_and_outage_does_not_fail_the_task(self):
        gateway, root = isolated_gateway(self)
        left, right = Path(root) / "left", Path(root) / "right"
        left.mkdir()
        right.mkdir()
        calls = []
        with patch("personal_context.make_transport", return_value=profile_transport(calls)), patch.dict(
                os.environ, {"NAVIS_PAC_TRANSPORT": "rest", "NAVIS_PAC_DATA_DIR": str(Path(root) / "pac-data"),
                             "NAVIS_PAC_BASE_URL": "http://127.0.0.1:9",
                             "NAVIS_PAC_KEY_FILE": str(Path(root) / "missing.key")}):
            with patch.object(gateway, "exe", return_value=sys.executable), patch.object(gateway.subprocess, "Popen"):
                created = gateway.handle("assign_task", {
                    "agent": "codex", "cwd": str(left), "message": "请整理长远目标"})
        self.assertEqual(created["state"], "submitted")
        self.assertEqual(created["personal_context"]["status"], "attached")
        self.assertEqual([name for name, _ in calls], ["context_get_capabilities", "context_get_profile"])
        self.assertLessEqual(calls[1][1]["max_chars"], BRIEFING_PROFILE_MAX_CHARS)
        prompt = gateway.db.execute("SELECT prompt FROM tasks WHERE id=?", (created["task_id"],)).fetchone()[0]
        self.assertIn(GOAL, prompt)
        self.assertNotIn(OTHER, prompt)
        self.assertNotIn(DISPUTED, prompt)
        names = [row[0] for row in gateway.db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        self.assertFalse(any("profile" in name or "memory" in name for name in names))
        with patch.dict(os.environ, {"NAVIS_PAC_TRANSPORT": "rest",
                                     "NAVIS_PAC_DATA_DIR": str(Path(root) / "pac-data"),
                                     "NAVIS_PAC_BASE_URL": "http://127.0.0.1:9",
                                     "NAVIS_PAC_KEY_FILE": str(Path(root) / "missing.key")}):
            with patch.object(gateway, "exe", return_value=sys.executable), patch.object(gateway.subprocess, "Popen"):
                failed_open = gateway.handle("assign_task", {
                    "agent": "codex", "cwd": str(right), "message": "另一件不依赖画像的事"})
        self.assertEqual(failed_open["state"], "submitted")
        self.assertEqual(failed_open["personal_context"]["status"], "unavailable")
        self.assertFalse(TOKEN in json.dumps(failed_open))


if __name__ == "__main__":
    unittest.main()
