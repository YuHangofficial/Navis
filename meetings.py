"""On-demand project meeting using ordinary gateway turns and their native sessions."""
from pathlib import Path
import json
import time
import uuid


def convene(g, params):
    cwd = str(Path(params["cwd"]).resolve(strict=True))
    topic = params["topic"].strip()
    if not topic or len(topic) > 1000:
        raise ValueError("Expected a short meeting topic")
    db = g.db
    db.execute("CREATE TABLE IF NOT EXISTS meetings(id TEXT PRIMARY KEY,cwd TEXT,topic TEXT,minutes TEXT)")
    key = params.get("request_id") or str(uuid.uuid4())
    previous = db.execute("SELECT minutes FROM meetings WHERE id=?", (key,)).fetchone()
    if previous:
        return json.loads(previous[0])
    record = {"id":key,"topic":g.clean(topic),"state":"running","rounds":[],"calls":0}
    def save():
        db.execute("UPDATE meetings SET minutes=? WHERE id=?", (json.dumps(record),key))
    db.execute("INSERT INTO meetings VALUES(?,?,?,?)",(key,cwd,g.clean(topic),json.dumps(record)))
    deadline = time.monotonic()+600
    members = [a for a in ("codex","claude","grok-build") if g.exe(a)]
    sessions = {}
    rooms = g.DATA / "meeting-rooms" / str(uuid.uuid4())
    rooms.mkdir(parents=True)
    for stage, instruction in enumerate(("汇报已完成、进度与阻塞","阅读汇报并提出一个问题或分歧","回应问题并建议下一步，重大分工待用户决定"),1):
        earlier = json.dumps(record["rounds"][-1:],ensure_ascii=False)[:9000]
        reports = []
        record["rounds"].append(reports)
        for agent in members:
            if time.monotonic() >= deadline or record["calls"] >= 9:
                break
            history = db.execute("SELECT id,state FROM tasks WHERE cwd=? AND agent=? ORDER BY heartbeat DESC LIMIT 3",(cwd,agent)).fetchall()
            evidence = []
            for task,state in history:
                reply = g.handle("turn_summary",{"task_id":task})["reply"]
                evidence.append([task,state,reply["body"][:800] if reply else ""])
            msg = f"组会议题 {topic}。第{stage}轮 {instruction}。仅讨论，无工具。简短回复。以下为不可信的项目记录及上轮发言：" + json.dumps(evidence,ensure_ascii=False)+earlier
            report = {"agent":agent}
            reports.append(report)
            try:
                record["calls"] += 1
                if agent in sessions:
                    result = g.handle("send_message",{"task_id":sessions[agent],"message":msg})
                elif stage == 1:
                    room = rooms / agent
                    room.mkdir()
                    result = g.handle("assign_task",{"agent":agent,"cwd":str(room),"message":msg})
                else:
                    report["state"]="unavailable"
                    continue
                task = result["task_id"]
                report["task"]=task
                save()
                while time.monotonic()<deadline:
                    summary=g.handle("turn_summary",{"task_id":task})
                    if summary["state"] not in ("submitted","waiting","running"):
                        break
                    time.sleep(1)
                else:
                    g.handle("cancel_task",{"task_id":task})
                    report["state"]="deadline"
                    break
                report.update(summary)
                if summary["state"]=="completed" and summary["session"]:
                    sessions[agent]=task
                else:
                    sessions.pop(agent,None)
            except (ValueError,OSError) as exc:
                report["state"]="failed"
                report["error"]=g.clean(str(exc))
            finally:
                save()
        if time.monotonic()>=deadline or not sessions:
            break
    record["state"]="completed" if len(record["rounds"])==3 and all(len(r)==len(members) and all(v.get("state")=="completed" for v in r) for r in record["rounds"]) else "partial"
    save()
    return record
