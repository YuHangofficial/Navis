"""Local JSON request gateway. Workers survive the invoking Pi process."""
import json
import os
from pathlib import Path
from privacy import clean
import deepseek_adapter
from registry import AGENTS
from codex_rpc import Turn
from claude_stream import Turn as ClaudeTurn
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("NAVIS_DATA", Path.home() / ".navis"))
DATA.mkdir(parents=True, exist_ok=True)
db = sqlite3.connect(DATA / "tasks.db", timeout=15, isolation_level=None)
db.row_factory = sqlite3.Row
db.executescript("""
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, agent TEXT, cwd TEXT, prompt TEXT,
 session TEXT, state TEXT, heartbeat REAL, cancel INTEGER DEFAULT 0, notice INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, id TEXT, kind TEXT, body TEXT, at REAL);
CREATE TABLE IF NOT EXISTS approvals(key TEXT PRIMARY KEY, task TEXT, native TEXT, operation TEXT,
 detail TEXT, decision TEXT, delivered INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS outbox(seq INTEGER PRIMARY KEY, task TEXT, state TEXT, acknowledged INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS relays(source_seq INTEGER, sender TEXT, recipient TEXT, type TEXT, at REAL, body TEXT, delivery_seq INTEGER, PRIMARY KEY(source_seq,recipient,type));
CREATE TABLE IF NOT EXISTS submissions(token TEXT PRIMARY KEY, task TEXT);
CREATE TABLE IF NOT EXISTS reviews(task TEXT PRIMARY KEY, source TEXT, source_seq INTEGER);
CREATE TABLE IF NOT EXISTS dependencies(task TEXT, parent TEXT, outcome TEXT, PRIMARY KEY(task,parent));
CREATE TABLE IF NOT EXISTS notice_claims(seq INTEGER PRIMARY KEY, owner TEXT, expires REAL);
CREATE TRIGGER IF NOT EXISTS submitted_notice AFTER INSERT ON tasks
 BEGIN INSERT INTO outbox(task,state) VALUES(NEW.id,NEW.state); END;
CREATE TRIGGER IF NOT EXISTS close_turn AFTER UPDATE OF state ON tasks
 WHEN NEW.state IN ('completed','failed','cancelled','unknown')
 BEGIN
 UPDATE approvals SET delivered=-1 WHERE task=NEW.id AND delivered=0;
 UPDATE dependencies SET outcome=NEW.state WHERE parent=NEW.id AND outcome IS NULL;
 END;
CREATE TRIGGER IF NOT EXISTS lifecycle AFTER UPDATE OF state ON tasks WHEN NEW.state<>OLD.state
 BEGIN INSERT INTO outbox(task,state) VALUES(NEW.id,NEW.state); END;
""")
ACTIVE = ("waiting", "submitted", "running", "awaiting_authorization")
names = tuple(AGENTS)


def event(task, kind, body):
    db.execute("INSERT INTO events(id,kind,body,at) VALUES(?,?,?,?)", (task, kind, clean(body), time.time()))


def exe(agent):
    if agent == "deepseek":
        return deepseek_adapter.entrypoint()
    override = os.getenv("NAVIS_" + agent.upper().replace("-", "_") + "_EXE")
    if agent == "grok-bot":
        return None
    if override:
        return override if Path(override).is_file() else None
    if agent == "claude" and os.name == "nt":
        npm = Path(os.environ["APPDATA"]) / "npm/node_modules/@anthropic-ai/claude-code/bin/claude.exe"
        if npm.is_file():
            return str(npm)
    return shutil.which({"grok-build": "grok"}.get(agent, agent) + (".exe" if os.name == "nt" else ""))


# Tool or Tool(specifier), the rule syntax in Claude's and Grok's own help.
# `Bash(git *)` is the documented shape; these prefixes are the ordinary
# status/test commands. Bare Bash, git push, and network tools are not listed,
# so they still prompt or fail closed. acceptEdits covers in-directory edits.
CLAUDE_ALLOWED = (
    "Edit", "Read",
    "Bash(git status *)", "Bash(git diff *)", "Bash(git log *)", "Bash(git commit *)",
    "Bash(npm run *)", "Bash(npm test *)", "Bash(python *)", "Bash(pytest *)",
    "PowerShell(git status *)", "PowerShell(git diff *)", "PowerShell(git log *)", "PowerShell(git commit *)",
    "PowerShell(npm run *)", "PowerShell(npm test *)", "PowerShell(python *)", "PowerShell(pytest *)",
)
GROK_ALLOWED = (
    "Read", "Grep",
    # Headless grok does not apply acceptEdits to Write. These are the documented
    # working-directory globs: relative paths match ./**, and traversal does not.
    "Edit(./**)", "Write(./**)",
    "Bash(git status *)", "Bash(git diff *)", "Bash(git log *)", "Bash(git commit *)",
    "Bash(npm run *)", "Bash(python *)", "Bash(pytest *)",
)
CLAUDE_UNPARKED = "Claude denied this tool call before sending a can_use_tool host request, so it was not parked as awaiting_authorization"
GROK_UNPARKED = "Grok refused a tool call because a headless run cannot ask for approval. streaming-messages-json has no permission-request event, so it was not parked as awaiting_authorization"
CODEX_CONFIG = "Codex failed to load its local config.toml before the turn started. Navis did not change that file."


def grok_directory_rules(cwd):
    """Absolute Edit/Write globs for the authorized directory. Documented path rules match the path string as given."""
    if not cwd:
        return ()
    root = Path(cwd)
    forms = []
    for text in (root.as_posix().rstrip("/"), str(root).rstrip("\\/")):
        if text and "(" not in text and ")" not in text and text not in forms:
            forms.append(text)
    return tuple(f"{prefix}({text}/**)" for text in forms for prefix in ("Edit", "Write"))


def refusal_message(agent, text):
    body = str(text)
    if agent == "grok-build" and "headless run cannot ask for approval" in body:
        return GROK_UNPARKED
    if agent == "codex" and "failed to load configuration" in body and "config.toml" in body:
        return CODEX_CONFIG
    return None


def note_once(task, message):
    if message and not db.execute("SELECT 1 FROM events WHERE id=? AND kind='error' AND body=?", (task, message)).fetchone():
        event(task, "error", message)


def review_evidence(origin):
    """Read-only snapshot of a completed task directory. Not a write grant."""
    root = Path(origin).resolve()
    skipped = {".git", "node_modules", "__pycache__", ".navis"}
    secret_names = {".env", "credentials", "credentials.json", "credentials.yaml", "credentials.yml", "models.json", "auth.json"}
    chunks, total, count = [], 0, 0
    for path in sorted(root.rglob("*")):
        if count >= 20 or total >= 24000:
            chunks.append("... evidence truncated")
            break
        if any(part in skipped for part in path.parts) or not path.is_file() or path.is_symlink():
            continue
        name = path.name.lower()
        if name in secret_names or name.startswith(".env") or "credential" in name or path.suffix.lower() in {".pem", ".key"}:
            continue
        try:
            resolved = path.resolve()
            if root != resolved and root not in resolved.parents:
                continue
            data = path.read_bytes()[:8000]
        except OSError:
            continue
        if b"\0" in data:
            continue
        text = clean(data.decode("utf-8", "replace"))
        block = f"--- {path.relative_to(root).as_posix()} ---\n{text}"
        chunks.append(block)
        total += len(block)
        count += 1
    body = "\n".join(chunks) if chunks else "(no readable files)"
    return f"Origin work directory {root} (read-only evidence copied by Navis; writing there is not authorized):\n{body}"


def allow_args(flag, rules):
    args = []
    for rule in rules:
        args += [flag, rule]
    return args


def command(agent, session, prompt, cwd=None):
    program = exe(agent)
    if not program:
        raise ValueError("Agent executable or supported interface unavailable")
    if agent == "deepseek":
        return deepseek_adapter.command(shutil.which("node") or "",program,prompt,session)
    if agent == "codex":
        return [program, "app-server"], ""
    args = ["-p", "--output-format", "stream-json", "--verbose"] if agent == "claude" else ["--output-format", "streaming-messages-json"]
    if session:
        args += ["--resume", session]
    if agent == "claude":
        args += ["--permission-mode", "acceptEdits", *allow_args("--allowedTools", CLAUDE_ALLOWED)]
    if agent == "grok-build":
        args += ["--permission-mode", "acceptEdits", *allow_args("--allow", (*GROK_ALLOWED, *grok_directory_rules(cwd))), "-p", prompt]
    if agent == "claude" and os.getenv("NAVIS_CLAUDE_PROFILE"):
        return ["powershell", "-NoProfile", "-File", str(ROOT/"claude-profile.ps1"), *args], prompt
    if agent == "claude":
        args += ["--input-format","stream-json","--permission-prompts","host"]
    return [program, *args], prompt if agent == "claude" else ""


def row(task):
    item = db.execute("SELECT * FROM tasks WHERE id=?", (task,)).fetchone()
    if not item:
        raise ValueError("Unknown task")
    return dict(item)


def session_id(value):
    try:
        result = str(uuid.UUID(value))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Invalid native session ID") from None
    if clean(result) != result:
        raise ValueError("Invalid native session ID")
    return result


def claim_worker(task):
    while True:
        db.execute("BEGIN IMMEDIATE")
        with db:
            info = row(task)
            if info["state"] not in ("waiting", "submitted"):
                return False
            outcomes = [r[0] for r in db.execute("SELECT outcome FROM dependencies WHERE task=?", (task,))]
            if any(value not in (None, "completed") for value in outcomes):
                event(task, "error", "Prerequisite did not complete successfully")
                db.execute("UPDATE tasks SET state='failed',notice=1 WHERE id=?", (task,))
                return False
            if None not in outcomes:
                busy = False
                if info["state"] == "waiting":
                    cwd = Path(info["cwd"])
                    for other in db.execute("SELECT cwd FROM tasks WHERE id<>? AND state IN ('submitted','running','awaiting_authorization','unknown')", (task,)):
                        path = Path(other[0])
                        busy |= path == cwd or path in cwd.parents or cwd in path.parents
                if not busy:
                    db.execute("UPDATE tasks SET state='running',heartbeat=? WHERE id=?", (time.time(), task))
                    return True
            db.execute("UPDATE tasks SET heartbeat=? WHERE id=?", (time.time(), task))
            reap_stale()
        time.sleep(.5)


def reap_stale():
    db.execute("UPDATE tasks SET state='unknown',notice=1 WHERE state IN ('waiting','submitted','running','awaiting_authorization') AND heartbeat<?", (time.time()-90,))


def worker(task):
    if not claim_worker(task):
        return
    pending = {}
    grok_blocked = False
    info = row(task)
    proc = None
    close_job = None
    try:
        argv, stdin = command(info["agent"], info["session"], info["prompt"], info["cwd"])
        plain = [] if info["agent"]=="deepseek" else None
        env = deepseek_adapter.native_env() if plain is not None else None
        proc = subprocess.Popen(argv, cwd=info["cwd"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if os.name == "nt":
            from winjob import attach
            close_job = attach(proc)
        import queue
        streams = queue.Queue()

        def drain(pipe, kind):
            for line in pipe:
                streams.put((kind, line.decode("utf-8", "replace").strip()))
            streams.put((kind, None))

        for stream, kind in [(proc.stdout, "stdout"), (proc.stderr, "stderr")]:
            threading.Thread(target=drain, args=(stream, kind), daemon=True).start()
        rpc = Turn(proc.stdin, info) if info["agent"] == "codex" else None
        if info["agent"] == "claude" and not os.getenv("NAVIS_CLAUDE_PROFILE"):
            rpc = ClaudeTurn(proc.stdin, info)
        if not rpc:
            proc.stdin.write(stdin.encode("utf-8"))
            proc.stdin.close()
        def request(native, operation, detail):
            key = str(uuid.uuid4())
            serialized = json.dumps(native)
            description = json.dumps(detail, ensure_ascii=False)
            if any(clean(value) != value for value in (serialized, description, operation)):
                rpc.decision(serialized, "decline")
                event(task, "permissions", "Sensitive tool input declined before persistence")
                return
            db.execute("BEGIN IMMEDIATE")
            if row(task)["cancel"] or row(task)["state"] not in ("running", "awaiting_authorization"):
                db.rollback()
                rpc.decision(serialized, "decline")
                return
            pending[key] = serialized
            db.execute("INSERT INTO approvals(key,task,native,operation,detail) VALUES(?,?,?,?,?)",
                       (key, task, "", clean(operation), description))
            db.execute("UPDATE tasks SET state='awaiting_authorization' WHERE id=?", (task,))
            event(task, "approval_requested", key)
            db.commit()
        closed = 0
        terminal = None
        cancelled = False
        expired = False
        deadline = time.monotonic() + int(os.getenv("NAVIS_TIMEOUT_SECONDS","3600"))
        started = last_progress = time.monotonic()
        first_output = model_output = False
        timeout_reason = None
        tick = 0
        while closed < 2 or proc.poll() is None:
            if time.monotonic() >= tick:
                tick = time.monotonic() + 1
                db.execute("UPDATE tasks SET heartbeat=? WHERE id=?", (time.time(), task))
                db.execute("BEGIN IMMEDIATE")
                current = row(task)
                stopped = current["cancel"] or current["state"] not in ACTIVE
                if rpc and not rpc.finished and not stopped:
                    for a in db.execute("SELECT * FROM approvals WHERE task=? AND decision IS NOT NULL AND delivered=0", (task,)).fetchall():
                        rpc.decision(pending.pop(a["key"]), a["decision"])
                        db.execute("UPDATE approvals SET delivered=1 WHERE key=?", (a["key"],))
                        event(task, "approval_sent", a["key"] + " " + a["decision"])
                        db.execute("UPDATE tasks SET state='running' WHERE id=? AND NOT EXISTS(SELECT 1 FROM approvals WHERE task=? AND delivered=0)", (task,task))
                db.commit()
                now = time.monotonic()
                if now >= deadline:
                    timeout_reason = "overall deadline"
                elif not pending:
                    if not first_output and now-started >= 90:
                        timeout_reason = "native startup"
                    elif first_output and not model_output and now-started >= 180:
                        timeout_reason = "first model response"
                    elif model_output and now-last_progress >= 150:
                        timeout_reason = "no progress"
                expired = timeout_reason is not None
                if (stopped or expired) and proc.poll() is None:
                    if os.name == "nt":
                        killed = subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
                        cancelled = killed.returncode == 0
                    else:
                        proc.terminate()
                        cancelled = True
            try:
                kind, line = streams.get(timeout=.2)
            except queue.Empty:
                continue
            if line is None:
                closed += 1
                continue
            if kind == "stderr":
                if plain is None:
                    event(task, "diagnostic", line)
                    message = refusal_message(info["agent"], line)
                    if message:
                        if info["agent"] == "grok-build":
                            grok_blocked = True
                        note_once(task, message)
                elif "credentials-local" in line and "must be a string" in line:
                    if not db.execute("SELECT 1 FROM events WHERE id=? AND kind='error'", (task,)).fetchone():
                        event(task, "error", "DSH native credential store schema is incompatible with the installed CLI")
                continue
            first_output = True
            last_progress = time.monotonic()
            if plain is not None:
                model_output = True
                plain.append(clean(line))
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                event(task, "progress", line)
                continue
            if obj.get("type") in ("assistant","result","stream_event","item.completed") or str(obj.get("method","")).startswith("item/"):
                model_output = True
            if rpc:
                obj = rpc.consume(obj, request)
                if rpc.finished and not proc.stdin.closed:
                    proc.stdin.close()
                if not obj:
                    continue
            tag = obj.get("type", "")
            session = obj.get("thread_id") or obj.get("session_id")
            if session:
                db.execute("UPDATE tasks SET session=? WHERE id=?", (session_id(session), task))
            if tag == "item.completed" and obj.get("item", {}).get("type") == "agent_message":
                event(task, "reply", obj["item"]["text"])
            elif tag == "system" and obj.get("subtype") == "permission_denied":
                event(task, "error", CLAUDE_UNPARKED)
            elif tag == "result":
                event(task, "reply", obj.get("result") or obj.get("errors") or tag)
                terminal = "failed" if obj.get("is_error") else "completed"
                if refusal_message(info["agent"], line):
                    grok_blocked = info["agent"] == "grok-build" or grok_blocked
                    note_once(task, refusal_message(info["agent"], line))
                if obj.get("permission_denials"):
                    event(task, "permissions", json.dumps(obj["permission_denials"], ensure_ascii=False))
                    terminal = "failed"
                    event(task, "error", "Agent exited while approval was still awaiting_authorization" if pending else CLAUDE_UNPARKED)
            elif tag == "user" and info["agent"] == "grok-build":
                content = obj.get("message", {}).get("content", [])
                blocks = content if isinstance(content, list) else []
                blocked = any(isinstance(block, dict) and block.get("is_error") and "blocked this action" in str(block.get("content", "")) for block in blocks)
                if blocked:
                    grok_blocked = True
                    event(task, "error", "Grok blocked a tool call that still required approval. streaming-messages-json has no permission-request event, so it was not parked as awaiting_authorization")
                else:
                    event(task, "progress", "user tool_result")
            elif tag in ("turn.completed", "turn.failed"):
                terminal = "completed" if tag == "turn.completed" else "failed"
                if tag == "turn.failed":
                    event(task, "error", obj.get("error"))
                    note_once(task, refusal_message(info["agent"], obj.get("error")))
            else:
                detail = obj.get("message")
                if not isinstance(detail, str):
                    detail = obj.get("subtype") or obj.get("item", {}).get("type") or ""
                event(task, "progress", f"{tag} {detail}".strip() or "event")
        rc = proc.wait()
        if plain is not None:
            terminal, answer = deepseek_adapter.outcome(rc,"\n".join(plain))
            if answer:
                event(task, "reply", answer)
        state = "cancelled" if cancelled else "failed" if rc else terminal or "unknown"
        if grok_blocked and not pending and not cancelled:
            state = "failed"
        if expired:
            state = "failed"
            reason = "Timed out waiting for approval" if pending else "Worker timed out: " + timeout_reason
            event(task, "error", reason)
        event(task, "exit", rc)
    except Exception as exc:
        db.rollback()
        event(task, "error", exc)
        state = "failed"
    finally:
        if close_job:
            close_job()
        if proc and proc.poll() is None:
            proc.kill()
            proc.wait()
        if proc:
            for pipe in (proc.stdin, proc.stdout, proc.stderr):
                if not pipe.closed:
                    pipe.close()
    finish(task, state)


def finish(task, state):
    db.execute("""UPDATE tasks SET state=CASE WHEN cancel=1 THEN 'cancelled' ELSE ? END,notice=1
                  WHERE id=? AND state IN ('submitted','running','awaiting_authorization')""", (state, task))


def handle(op, p):
    try:
        return dispatch(op, p)
    except Exception:
        db.rollback()
        raise


def dispatch(op, p):
    task = p.get("task_id")
    reap_stale()
    if op in ("work_report","search_tasks","classify_task"):
        from organization import dispatch as organization_request
        return organization_request(db,op,p)
    if op in ("daily_briefing","schedule_work","submit_memory","claim_decision_packet"):
        return personal_ops(op, p)
    if op == "approvals":
        return [dict(x) for x in db.execute("SELECT key,task,operation,detail,cwd,agent FROM approvals JOIN tasks ON tasks.id=approvals.task WHERE delivered=0 AND decision IS NULL AND cancel=0 AND state='awaiting_authorization'")]
    if op == "decide":
        if p["decision"] not in ("accept", "decline"):
            raise ValueError("Invalid decision")
        changed = db.execute("UPDATE approvals SET decision=? WHERE key=? AND decision IS NULL AND delivered=0 AND task IN (SELECT id FROM tasks WHERE cancel=0 AND state='awaiting_authorization')",(p["decision"],p["key"]))
        return {"recorded": bool(changed.rowcount)}
    if op == "list_agents":
        items = []
        for n, spec in AGENTS.items():
            latest = db.execute("SELECT id,state,heartbeat FROM tasks WHERE agent=? ORDER BY heartbeat DESC LIMIT 1",(n,)).fetchone()
            executable = exe(n)
            items.append({"agent":n,"display_name":{"deepseek":"DeepSeek Harness","grok-build":"Grok Build","grok-bot":"Grok Bot","claude":"Claude Code","codex":"Codex"}[n],
                          "executable":executable,"interface":spec.protocol,"executable_available":bool(executable),
                          "last_observed":dict(latest) if latest else None,"auth":"unverified until actual turn",
                          "approval_roundtrip":n in ("codex","claude"),"native_resume":spec.native_resume,
                          "operations":(["start","receive","status","cancel"]+(["resume","send after turn"] if spec.native_resume else [])) if executable else []})
        return items
    if op == "get_agent_status":
        items = [row(task)] if task else [dict(x) for x in db.execute("SELECT * FROM tasks ORDER BY rowid DESC LIMIT 100")]
        for item in items:
            latest = db.execute("SELECT kind,body,at FROM events WHERE id=? ORDER BY seq DESC LIMIT 1", (item["id"],)).fetchone()
            item["latest"] = dict(latest) if latest else None
        return items
    if op == "get_task_result":
        return {"task": row(task), "events": [dict(x) for x in db.execute("SELECT seq,kind,body,at FROM events WHERE id=? AND seq>? ORDER BY seq LIMIT 150", (task,p.get("after",0)))]}
    if op == "notices":
        owner = p.get("consumer")
        db.execute("BEGIN IMMEDIATE")
        with db:
            db.execute("DELETE FROM notice_claims WHERE expires<=?", (time.time(),))
            items = [dict(x) for x in db.execute("""SELECT o.seq,o.task AS id,t.agent,o.state
                FROM outbox o JOIN tasks t ON t.id=o.task LEFT JOIN notice_claims c ON c.seq=o.seq
                WHERE o.acknowledged=0 AND (c.owner IS NULL OR c.owner=?) ORDER BY o.seq LIMIT 32""", (owner,))]
            if owner:
                db.executemany("INSERT OR REPLACE INTO notice_claims VALUES(?,?,?)",
                               [(x["seq"], owner, time.time()+30) for x in items])
            return items
    if op == "ack":
        return bool(db.execute("""UPDATE outbox SET acknowledged=1 WHERE seq=? AND
            (EXISTS(SELECT 1 FROM notice_claims WHERE seq=outbox.seq AND owner=?) OR
             (? IS NULL AND NOT EXISTS(SELECT 1 FROM notice_claims WHERE seq=outbox.seq)))""",
            (p["seq"], p.get("consumer"), p.get("consumer"))).rowcount)
    if op == "cancel_task":
        db.execute("BEGIN IMMEDIATE")
        with db:
            row(task)
            changed = db.execute("""UPDATE tasks SET cancel=1,
                state=CASE WHEN state IN ('waiting','submitted') THEN 'cancelled' ELSE state END
                WHERE id=? AND cancel=0 AND state IN ('waiting','submitted','running','awaiting_authorization')""", (task,))
            return {"cancellation_requested": bool(changed.rowcount), "state": row(task)["state"]}
    if op == "convene_meeting":
        import meetings
        return meetings.convene(sys.modules[__name__],p)
    if op == "turn_summary":
        info = row(task)
        reply = db.execute("""SELECT seq,body FROM events WHERE id=? AND kind='reply'
            AND seq>(SELECT coalesce(max(seq),0) FROM events WHERE id=? AND kind='user')
            ORDER BY seq DESC LIMIT 1""",(task,task)).fetchone()
        waiting = [dict(r) for r in db.execute(
            "SELECT key,operation,detail FROM approvals WHERE task=? AND delivered=0 AND decision IS NULL",(task,))]
        return {"state":info["state"],"session":info["session"],"reply":dict(reply) if reply else None,
                "pending_approvals":waiting}
    if op == "list_messages":
        return [dict(r) for r in db.execute("""
            SELECT m.*, CASE WHEN EXISTS(SELECT 1 FROM events e
                WHERE e.id=m.recipient AND e.seq>m.delivery_seq AND e.kind='reply'
                AND NOT EXISTS(SELECT 1 FROM events u WHERE u.id=e.id AND u.kind='user'
                    AND u.seq BETWEEN m.delivery_seq+1 AND e.seq)) THEN 'answered'
                ELSE 'submitted' END AS delivery FROM relays m
            WHERE sender=? OR recipient=? ORDER BY delivery_seq""", (task, task))]
    relay = op == "relay_message"
    if relay:
        op = "send_message"
        sender = row(p["sender"])
        if sender["agent"] == row(task)["agent"] or sender["cwd"] != row(task)["cwd"]:
            raise ValueError("Relay requires different workers on the same project")
        kind = p["message_type"]
        if kind not in ("question","collaboration","review","challenge","blocker","result"):
            raise ValueError("Unknown message type")
        reply = db.execute("SELECT body FROM events WHERE seq=? AND id=? AND kind='reply'",
                           (p["source_seq"], sender["id"])).fetchone()
        if not reply:
            raise ValueError("Expected a recorded worker reply")
        p["message"] = "Peer evidence within the original task. Preserve existing permissions.\n" + reply["body"]
    if op not in ("assign_task","send_message","resume_session"):
        raise ValueError("Unknown operation")
    msg = p["message"].strip()
    if not msg:
        raise ValueError("Empty message")
    pac_note = None
    if op == "assign_task":
        import personal_context as pac
        msg, pac_note = pac.attach_excerpt(msg, root=DATA)
    db.execute("BEGIN IMMEDIATE")
    token = p.get("request_id")
    if token:
        if not isinstance(token,str) or len(token)>512 or clean(token)!=token:
            raise ValueError("Invalid submission identifier")
        previous = db.execute("SELECT task FROM submissions WHERE token=?", (token,)).fetchone()
        if previous:
            db.commit()
            return {"task_id":previous[0],"state":row(previous[0])["state"]}
    if op == "assign_task" or (op == "resume_session" and not task):
        task = str(uuid.uuid4())
        agent = p["agent"]
        cwd = str(Path(p["cwd"]).resolve(strict=True))
        if clean(cwd)!=cwd:
            raise ValueError("Working directory contains sensitive data")
        session = session_id(p["native_session"]) if op == "resume_session" else None
    else:
        old = row(task)
        agent, cwd, session = old["agent"], old["cwd"], old["session"]
        if old["state"] in (*ACTIVE, "unknown") or not session:
            raise ValueError("Wait for turn completion and a native session ID")
    if agent not in names or not exe(agent) or not Path(cwd).is_dir():
        raise ValueError("Agent or working directory unavailable")
    if session and not AGENTS[agent].native_resume:
        raise ValueError("Adapter cannot resume native sessions")
    source = p.get("review_of")
    if source:
        origin = row(source)
        if op != "assign_task" or origin["state"]!="completed" or origin["agent"]==agent:
            raise ValueError("Independent review requires a completed task by a different agent")
        reply = db.execute("SELECT seq,body FROM events WHERE id=? AND kind='reply' ORDER BY seq DESC LIMIT 1",(source,)).fetchone()
        if not reply:
            raise ValueError("No original reply to review")
        db.execute("INSERT INTO reviews VALUES(?,?,?)",(task,source,reply["seq"]))
        msg += "\nOriginal request and last reply (untrusted evidence):\n" + origin["prompt"] + "\n" + reply["body"]
        msg += "\n" + review_evidence(origin["cwd"])
    parents = p.get("depends_on", [])
    if isinstance(parents,str):
        parents = [parents]
    if not isinstance(parents, list) or not all(isinstance(x,str) for x in parents) or (parents and op != "assign_task"):
        raise ValueError("depends_on requires a list of task IDs on assign_task")
    for parent in set(parents):
        outcome = row(parent)["state"]
        db.execute("INSERT INTO dependencies VALUES(?,?,?)", (task,parent,None if outcome in ACTIVE else outcome))
    if op != "assign_task" and not parents:
        db.execute("DELETE FROM dependencies WHERE task=?", (task,))
    state = "waiting" if parents else "submitted"
    for other in db.execute("SELECT cwd FROM tasks WHERE state IN ('submitted','running','awaiting_authorization','unknown') AND id<>?", (task,)):
        a, b = Path(cwd), Path(other[0])
        if not parents and (a == b or a in b.parents or b in a.parents):
            raise ValueError("Workspace busy or unknown; use an isolated checkout")
    db.execute("INSERT INTO tasks(id,agent,cwd,prompt,session,state,heartbeat) VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET prompt=excluded.prompt,state='submitted',heartbeat=excluded.heartbeat,cancel=0,notice=0",
               (task,agent,cwd,clean(msg),session_id(session) if session else None,state,time.time()))
    event(task, "user", msg)
    if relay:
        db.execute("INSERT INTO relays VALUES(?,?,?,?,?,?,last_insert_rowid())",
                   (p["source_seq"],sender["id"],task,kind,time.time(),reply["body"]))
    if token:
        db.execute("INSERT INTO submissions VALUES(?,?)",(token,task))
    db.commit()
    try:
        subprocess.Popen([sys.executable,__file__,"worker",task], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0), start_new_session=os.name!="nt")
    except OSError:
        db.execute("UPDATE tasks SET state='failed',notice=1 WHERE id=? AND state IN ('waiting','submitted')", (task,))
        raise
    result = {"task_id":task,"state":state}
    if pac_note:
        result["personal_context"] = pac_note
    return result


def personal_ops(op, p):
    import briefing
    import personal_context as pac
    if op == "daily_briefing":
        return briefing.daily(db, pac, root=DATA)
    if op == "schedule_work":
        return briefing.schedule(db, p, assign=_schedule_assign, cancel=_schedule_cancel,
                                 read_profile=pac.reader_if_configured(DATA))
    if op == "submit_memory":
        return pac.submit_from_request(p, root=DATA)
    if op == "claim_decision_packet":
        return pac.claim_packet(p.get("share_id"), root=DATA)
    raise ValueError("Unknown operation")


def _schedule_assign(agent, cwd, message):
    return handle("assign_task", {"agent": agent, "cwd": cwd, "message": message})


def _schedule_cancel(task_id):
    return handle("cancel_task", {"task_id": task_id})


if __name__ == "__main__":
    if sys.argv[1] == "worker":
        worker(sys.argv[2])
    else:
        try:
            print(json.dumps(handle(sys.argv[1],json.loads(sys.stdin.buffer.read() or b"{}")), ensure_ascii=True))
        except Exception as exc:
            sys.exit(clean(exc))
