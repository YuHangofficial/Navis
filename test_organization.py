import sqlite3
import unittest
from datetime import datetime

from organization import LOCAL, dispatch, period_bounds


class History(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE tasks(id TEXT, agent TEXT,cwd TEXT,state TEXT,session TEXT);
            CREATE TABLE events(seq INTEGER PRIMARY KEY,id TEXT,kind TEXT,body TEXT,at REAL);
            INSERT INTO tasks VALUES('a','codex','D:/project','running','one');
            INSERT INTO tasks VALUES('b','claude','D:/other','failed','two');
        """)
        yesterday,today = period_bounds("yesterday")
        self.db.executemany("INSERT INTO events(id,kind,body,at) VALUES(?,?,?,?)",[
            ("a","user","Read older report",yesterday+1),("a","reply","first result",today-1),
            ("a","user","new instruction",today+1),("b","error","provider offline",today+1)])

    def tearDown(self):
        self.db.close()

    def test_history_is_bounded(self):
        report = dispatch(self.db,"work_report",{"period":"yesterday"})
        self.assertEqual([x["id"] for x in report["tasks"]],["a"])
        self.assertEqual(report["tasks"][0]["observations"][0]["body"],"first result")

    def test_search_and_classify(self):
        dispatch(self.db,"classify_task",{"task_id":"b","choice":"user","note":"fix service"})
        result = dispatch(self.db,"search_tasks",{"agent":"claude","project":"D:/other","state":"failed"})
        self.assertEqual(result["tasks"][0]["classification"],"user")
        result = dispatch(self.db,"search_tasks",{"query":"older report"})
        self.assertEqual([r["id"] for r in result["tasks"]],["a"])
        self.assertEqual({r["id"] for r in dispatch(self.db,"work_report",{"period":"pending"})["tasks"]},{"a","b"})

    def test_week_starts_monday(self):
        start,end = period_bounds("week",datetime(2026,12,5,10,tzinfo=LOCAL))
        self.assertEqual(datetime.fromtimestamp(start,LOCAL).day,30)
        self.assertEqual(end-start,7*86400)
