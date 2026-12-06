"""Briefing and scheduling tests. Fixtures only; no live Personal Context store."""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from briefing import compose, normalize_choice, schedule
from organization import period_bounds


GOAL = "最近要把司南的今日安排做出来"
OTHER = "不该进入这次安排的兴趣事实"
MARKER = "PROFILE-ONLY-FACT"


def memory_db():
    import sqlite3
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE tasks(id TEXT, agent TEXT, cwd TEXT, state TEXT, prompt TEXT, session TEXT)")
    db.execute("CREATE TABLE events(seq INTEGER PRIMARY KEY, id TEXT, kind TEXT, body TEXT, at REAL)")
    return db


class Recommendation(unittest.TestCase):
    def test_yesterday_leftovers_and_today_plan(self):
        yesterday = [
            {"id": "y-open", "agent": "codex", "cwd": "/work", "current_state": "failed",
             "original_task": "修昨天的接口"},
            {"id": "y-done", "agent": "codex", "cwd": "/work", "current_state": "completed",
             "original_task": "已经写完"},
        ]
        today = [
            {"id": "t-run", "agent": "claude", "cwd": "/other", "current_state": "awaiting_authorization",
             "original_task": "今天等批准"},
        ]
        pending = yesterday + today + [
            {"id": "older", "agent": "codex", "cwd": "/old", "current_state": "failed",
             "original_task": "更早留下的失败"},
        ]
        facts = [
            {"id": "need", "version": 4, "fact_key": "profile.current_needs", "content": GOAL,
             "current_state": "current", "trust": "user_confirmed", "source": "owner"},
            {"id": "disputed", "version": 2, "fact_key": "profile.goals", "content": "争议中的目标",
             "current_state": "disputed", "trust": "user_confirmed", "source": "owner"},
            {"id": "interest", "version": 1, "fact_key": "profile.interests", "content": OTHER,
             "current_state": "current", "trust": "user_confirmed", "source": "owner"},
            {"id": "habit", "version": 1, "fact_key": "profile.work_habits", "content": "先写测试",
             "current_state": "current", "trust": "agent_recorded_data", "source": "codex"},
        ]
        report = compose(yesterday, today, pending, facts)
        self.assertEqual(report["headline"], "昨天留下的和今天可以做的")
        self.assertEqual([item["source_id"] for item in report["left_yesterday"]], ["y-open"])
        self.assertEqual(report["left_yesterday"][0]["suggested_choice"], "agent")
        today_ids = [item["source_id"] for item in report["today"]]
        self.assertEqual(today_ids, ["t-run", "older"])
        self.assertEqual(report["today"][0]["suggested_choice"], "user")
        self.assertEqual([item["source_id"] for item in report["personal"]], ["need", "habit"])
        self.assertIn(GOAL, report["personal"][0]["title"])
        self.assertNotIn(OTHER, json_text(report["personal"]))
        self.assertNotIn("争议中的目标", json_text(report["personal"]))
        self.assertIn("尚未经你确认", report["personal"][1]["note"])
        self.assertIn("项目记忆不在可调用接口中", report["layers"]["project_memory"])
        self.assertIn("不写入司南", report["layers"]["long_term"])
        with self.assertRaises(ValueError):
            normalize_choice("推迟或取消")

    def test_schedule_records_the_choice_without_copying_profile(self):
        db = memory_db()
        self.addCleanup(db.close)
        db.execute("INSERT INTO tasks VALUES('run','codex','/work','running','正在做',NULL)")
        db.execute("INSERT INTO tasks VALUES('fail','codex','/work','failed','修昨天的接口',NULL)")
        started = []

        def assign(agent, cwd, message):
            started.append((agent, cwd, message))
            db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?)", ("new", agent, cwd, "submitted", message, None))
            return {"task_id": "new", "state": "submitted"}

        cancelled = []
        own = schedule(db, {"source_kind": "task", "source_id": "fail", "choice": "我自己做"}, assign, cancelled.append)
        self.assertEqual(own["choice"], "user")
        self.assertEqual(own["worker"], "none")
        self.assertFalse(own["saved_to_personal_context"])
        self.assertEqual(started, [])
        held = schedule(db, {"source_kind": "task", "source_id": "run", "choice": "deferred"}, assign, cancelled.append)
        self.assertEqual(held["worker"], "none")
        self.assertEqual(cancelled, [])
        busy = schedule(db, {"source_kind": "task", "source_id": "run", "choice": "agent"}, assign, cancelled.append)
        self.assertEqual(busy["worker"], "already_running")
        self.assertEqual(started, [])
        delegated = schedule(db, {"source_kind": "task", "source_id": "fail", "choice": "agent"}, assign, cancelled.append)
        self.assertEqual(delegated["worker"], "started")
        self.assertNotIn(MARKER, started[-1][2])
        self.assertIn("修昨天的接口", started[-1][2])
        schedule(db, {"source_kind": "task", "source_id": "run", "choice": "cancel"}, assign, cancelled.append)
        self.assertEqual(cancelled, ["run"])

        def read_profile():
            return {"items": [
                {"id": "need", "version": 4, "fact_key": "profile.current_needs", "content": MARKER,
                 "current_state": "current", "trust": "user_confirmed", "source": "owner"},
                {"id": "other", "version": 1, "fact_key": "profile.interests", "content": OTHER,
                 "current_state": "current", "trust": "user_confirmed", "source": "owner"},
                {"id": "old", "version": 1, "fact_key": "profile.goals", "content": "过期目标",
                 "current_state": "disputed", "trust": "user_confirmed", "source": "owner"},
            ]}

        profile = schedule(db, {"source_kind": "profile", "source_id": "need", "choice": "joint",
                                "agent": "claude", "cwd": "/isolated"}, assign, cancelled.append, read_profile)
        self.assertEqual(profile["worker"], "started")
        self.assertIn(MARKER, started[-1][2])
        self.assertNotIn(OTHER, started[-1][2])
        self.assertFalse(profile["saved_to_personal_context"])
        stale = schedule(db, {"source_kind": "profile", "source_id": "old", "choice": "agent",
                              "agent": "codex", "cwd": "/isolated"}, assign, cancelled.append, read_profile)
        self.assertFalse(stale["scheduled"])
        remembered = schedule(db, {"source_kind": "profile", "source_id": "need", "choice": "user"},
                              assign, cancelled.append, read_profile)
        self.assertEqual(remembered["worker"], "none")
        stored = " ".join(str(value) for row in db.execute("SELECT source_id,choice,note FROM schedules") for value in row)
        self.assertNotIn(MARKER, stored)
        self.assertNotIn(OTHER, stored)
        names = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        self.assertIn("schedules", names)
        self.assertNotIn("profile", names)


def json_text(value):
    import json
    return json.dumps(value, ensure_ascii=False)


class GatewayBriefing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        spec = importlib.util.spec_from_file_location("isolated_gateway_briefing", Path(__file__).with_name("gateway.py"))
        self.g = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"NAVIS_DATA": self.root}):
            spec.loader.exec_module(self.g)
        self.addCleanup(self.g.db.close)
        start, _end = period_bounds("yesterday")
        now = time.time()
        self.g.db.execute("INSERT INTO tasks(id,agent,cwd,prompt,session,state,heartbeat) VALUES(?,?,?,?,?,?,?)",
                          ("y1", "codex", self.root, "修昨天的接口", None, "failed", now))
        self.g.db.execute("INSERT INTO events(id,kind,body,at) VALUES(?,?,?,?)",
                          ("y1", "user", "修昨天的接口", start + 30))

    def test_daily_briefing_uses_task_history_without_a_live_service(self):
        report = self.g.handle("daily_briefing", {})
        self.assertEqual([item["source_id"] for item in report["left_yesterday"]], ["y1"])
        self.assertEqual(report["personal_context"]["status"], "not_configured")
        self.assertEqual(report["personal"], [])
        fact = {"id": "need", "version": 4, "fact_key": "profile.current_needs", "content": GOAL,
                "current_state": "current", "trust": "user_confirmed", "source": "owner"}

        def read_current(max_chars, transport=None, root=None):
            self.assertLessEqual(max_chars, 4000)
            self.assertIsNone(transport)
            return {"revision": "rev", "truncated": False, "can_write": False, "items": [fact],
                    "categories": ["profile.current_needs"], "version": "0.2.0a1"}

        with patch("personal_context.configured", return_value=True), patch(
                "personal_context.read_current", read_current):
            personalized = self.g.handle("daily_briefing", {})
        self.assertEqual(personalized["personal_context"]["status"], "read")
        self.assertIn(GOAL, personalized["personal"][0]["title"])
        stored = " ".join(row[0] or "" for row in self.g.db.execute(
            "SELECT body FROM events UNION ALL SELECT prompt FROM tasks"))
        self.assertNotIn(GOAL, stored)
        with patch.object(self.g, "exe", return_value=sys.executable), patch.object(self.g.subprocess, "Popen"):
            scheduled = self.g.handle("schedule_work", {
                "source_kind": "task", "source_id": "y1", "choice": "agent"})
        self.assertTrue(scheduled["scheduled"])
        self.assertFalse(scheduled["saved_to_personal_context"])
        self.assertNotEqual(scheduled["task_id"], "y1")
        self.assertEqual(self.g.db.execute(
            "SELECT choice FROM classifications WHERE task=? ORDER BY seq DESC LIMIT 1", ("y1",)).fetchone()[0], "agent")
        packet = '{"kind":"personal-context-decision-packet","version":1}'
        digest = hashlib.sha256(packet.encode()).hexdigest()

        def transport(method, arguments):
            if method == "decision_claim_packet":
                return {"status": "delivered", "packet": packet, "sha256": digest, "share_id": "s1"}
            if method == "context_submit_memory_reports":
                return {"status": "pending", "batch_id": "b", "accepted": 1}
            raise AssertionError(method)

        before = self.g.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        with patch("personal_context.make_transport", return_value=transport):
            claimed = self.g.handle("claim_decision_packet", {"share_id": "s1"})
            submitted = self.g.handle("submit_memory", {"reports_json": json.dumps([{
                "operation": "create", "category": "profile.goals", "content": "记住长期目标",
                "evidence": "用户说请记住", "reason": "稳定目标"}])})
        self.assertEqual(claimed["status"], "delivered")
        self.assertFalse(submitted["saved"])
        self.assertEqual(self.g.db.execute("SELECT COUNT(*) FROM events").fetchone()[0], before)
        stored_after = " ".join(row[0] or "" for row in self.g.db.execute(
            "SELECT body FROM events UNION ALL SELECT prompt FROM tasks"))
        self.assertNotIn("personal-context-decision-packet", stored_after)
        self.assertNotIn("记住长期目标", stored_after)


if __name__ == "__main__":
    unittest.main()
