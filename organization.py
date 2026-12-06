"""Time-bounded work history over the gateway's SQLite records."""
from datetime import datetime, timedelta, timezone
import time

from privacy import clean


CHOICES = {"user", "agent", "joint", "deferred", "cancel", "undecided"}
LOCAL = timezone(timedelta(hours=8), "Asia/Shanghai")


def period_bounds(period, now=None):
    today = (now or datetime.now(LOCAL)).astimezone(LOCAL).replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "yesterday":
        return (today-timedelta(days=1)).timestamp(), today.timestamp()
    if period == "today":
        return today.timestamp(), (today+timedelta(days=1)).timestamp()
    if period in ("week", "this_week"):
        start = today-timedelta(days=today.weekday())
        return start.timestamp(), (start+timedelta(days=7)).timestamp()
    if period in ("all", "pending"):
        return 0, time.time()+1
    raise ValueError("Unknown report period")


def dispatch(db, op, p):
    db.execute("""CREATE TABLE IF NOT EXISTS classifications(
        seq INTEGER PRIMARY KEY, task TEXT, choice TEXT, note TEXT, at REAL)""")
    if op == "classify_task":
        task = p["task_id"]
        choice = p.get("choice", p.get("classification"))
        if choice not in CHOICES or not db.execute("SELECT 1 FROM tasks WHERE id=?", (task,)).fetchone():
            raise ValueError("Unknown classification or task")
        note = clean(p.get("note", ""))
        db.execute("INSERT INTO classifications(task,choice,note,at) VALUES(?,?,?,?)",(task,choice,note,time.time()))
        return {"task_id":task,"classification":choice,"effect":"recorded user decision only"}
    period = p.get("period", "all")
    start,end = period_bounds(period)
    clauses, params = [], []
    if op == "work_report" and period != "pending":
        clauses.append("EXISTS(SELECT 1 FROM events e WHERE e.id=t.id AND e.at>=? AND e.at<?)")
        params.extend([start,end])
    if period == "pending":
        clauses.append("t.state NOT IN ('completed','cancelled')")
    for column,key in [("agent","agent"),("state","state"),("cwd","project")]:
        if p.get(key):
            clauses.append("t."+column+"=?")
            params.append(p[key])
    if p.get("query"):
        clauses.append("""(instr(lower(t.cwd),lower(?)) OR instr(lower(t.agent),lower(?))
              OR EXISTS(SELECT 1 FROM events e WHERE e.id=t.id AND e.kind IN ('user','reply') AND instr(lower(e.body),lower(?))))""")
        params.extend([p["query"]]*3)
    where = " WHERE "+" AND ".join(clauses) if clauses else ""
    limit = max(1,min(int(p.get("limit",30)),100))
    rows = db.execute("""SELECT t.id,t.agent,t.cwd,t.state AS current_state,t.session,
        (SELECT body FROM events WHERE id=t.id AND kind='user' ORDER BY seq LIMIT 1) AS original_task,
        (SELECT choice FROM classifications WHERE task=t.id ORDER BY seq DESC LIMIT 1) AS classification,
        (SELECT max(at) FROM events WHERE id=t.id AND at>=? AND at<?) AS last_activity_in_period
        FROM tasks t""" + where + " ORDER BY last_activity_in_period DESC,t.rowid DESC LIMIT ?",[start,end,*params,limit+1]).fetchall()
    items = []
    for r in rows[:limit]:
        item = dict(r)
        item["observations"] = [dict(e) for e in db.execute("""SELECT seq,kind,substr(body,1,1200) AS body,at FROM events
            WHERE id=? AND at>=? AND at<? AND kind IN ('user','reply','error','exit','approval_requested','approval_sent')
            ORDER BY seq DESC LIMIT 6""",(item["id"],start,end))]
        items.append(item)
    return {"period":period,"timezone":"Asia/Shanghai","tasks":items,"truncated":len(rows)>limit,
            "source":"persisted task events; current_state is as of query time"}
