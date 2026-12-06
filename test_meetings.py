from pathlib import Path
import unittest
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import sqlite3
from unittest.mock import Mock
import meetings


class MeetingTests(unittest.TestCase):
    def test_round_budget_and_replay(self):
        with TemporaryDirectory() as directory:
            db = sqlite3.connect(":memory:")
            self.addCleanup(db.close)
            db.execute("create table tasks(id,state,cwd,agent,heartbeat)")
            def handle(op, params):
                if op == "turn_summary":
                    return dict(state="completed", session="session", reply=dict(body="report", seq=1))
                return dict(task_id=params.get("agent", params.get("task_id")))
            gateway = SimpleNamespace(DATA=Path(directory),db=db,clean=str,exe=lambda a: a,handle=Mock(side_effect=handle))
            args=dict(topic="review",cwd=directory,request_id="test")
            record=meetings.convene(gateway,args)
            self.assertEqual((record["calls"],record["state"]),(9,"completed"))
            gateway.handle.reset_mock()
            self.assertEqual(record,meetings.convene(gateway,args))
            gateway.handle.assert_not_called()
