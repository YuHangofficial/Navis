"""What was left yesterday, and what to do today.

The recommendation reads current Personal Context facts and Navis task history.
It does not store the profile. Scheduling records the owner's classification in
Navis and, when they ask for an agent, starts one worker. classify_task remains
a record-only decision; this module is the path that also schedules.

Project memory is not available from the Service contract and is not read.
"""
import time
import uuid

from organization import CHOICES, dispatch as organization_dispatch
from personal_context import (
    BRIEFING_EXCERPT_MAX_CHARS, BRIEFING_KEYS, FACT_LABELS, public_error, render_excerpt,
)
from privacy import clean


LABELS = {
    "user": "我自己做",
    "agent": "交给执行者",
    "joint": "一起做",
    "deferred": "推迟",
    "cancel": "取消",
}
ALIASES = {label: key for key, label in LABELS.items()}
DONE = {"completed", "cancelled"}
ACTIVE = ("waiting", "submitted", "running", "awaiting_authorization")
LAYERS = {
    "long_term": "长期事实在 Personal Context。这里只引用当前事实，不写入司南。",
    "session": "这次读到的摘录只用于本次简报，调用结束即丢弃。",
    "organization": "任务历史在司南自己的记录里。",
    "project_memory": "项目记忆不在可调用接口中，没有读取。",
}


def normalize_choice(value):
    if value == "推迟或取消":
        raise ValueError("请明确选择推迟或取消")
    if value in LABELS:
        return value
    if value in ALIASES:
        return ALIASES[value]
    raise ValueError("请选择：我自己做、交给执行者、一起做、推迟或取消")


def pick_facts(items, max_chars=BRIEFING_EXCERPT_MAX_CHARS):
    """Current goals, near-term needs, and working style only."""
    ranked = [item for item in items or []
              if item.get("current_state") == "current" and item.get("fact_key") in BRIEFING_KEYS]
    ranked.sort(key=lambda item: (BRIEFING_KEYS.index(item["fact_key"]), str(item.get("id") or "")))
    chosen, used = [], 0
    for item in ranked:
        text = str(item.get("content") or item.get("value") or "")
        if used and used + len(text) > max_chars:
            continue
        if len(text) > max_chars:
            item = dict(item)
            item["content"] = text[:max_chars]
            item["excerpt_clipped"] = True
            text = item["content"]
        chosen.append(item)
        used += len(text)
    return chosen


def _suggestion(task):
    choice = task.get("classification")
    if choice in CHOICES and choice != "undecided":
        return choice
    state = task.get("current_state")
    if state == "awaiting_authorization":
        return "user"
    if state == "failed":
        return "agent"
    return "undecided"


def _advice(state):
    return {
        "awaiting_authorization": "需要你在交互窗口里批准或拒绝。",
        "failed": "执行没有完成，可以交给执行者重做，也可以自己处理。",
        "running": "还在进行。",
        "submitted": "已经下达，还没有结果。",
        "waiting": "在等前置事项。",
    }.get(state, "请选择怎么处理。")


def _task_item(task, section):
    choice = _suggestion(task)
    title = str(task.get("original_task") or task.get("id") or "")[:80]
    return {
        "source_kind": "task",
        "source_id": task.get("id"),
        "section": section,
        "title": title,
        "state": task.get("current_state"),
        "agent": task.get("agent"),
        "recommendation": _advice(task.get("current_state")),
        "suggested_choice": choice,
        "suggested_label": LABELS.get(choice, "还没定"),
        "provenance": {"store": "navis", "task_id": task.get("id"), "state": task.get("current_state")},
    }


def _profile_item(fact):
    label = FACT_LABELS.get(fact.get("fact_key"), "个人事实")
    trust = fact.get("trust")
    return {
        "source_kind": "profile",
        "source_id": fact.get("id"),
        "section": "个人长期背景",
        "title": label + "：" + str(fact.get("content") or "")[:180],
        "state": "current",
        "recommendation": "这是长期事实，不是司南任务。需要安排时再选择怎么处理。",
        "suggested_choice": "undecided",
        "suggested_label": "还没定",
        "trust": trust,
        "note": "尚未经你确认，不能当作已定事实。" if trust == "agent_recorded_data" else "",
        "provenance": {
            "store": "personal-context",
            "id": fact.get("id"),
            "version": fact.get("version"),
            "fact_key": fact.get("fact_key"),
            "source": fact.get("source"),
            "trust": trust,
        },
    }


def compose(yesterday, today, pending, facts):
    leftovers, seen = [], set()
    for task in yesterday:
        if task.get("current_state") in DONE or not task.get("id"):
            continue
        leftovers.append(_task_item(task, "昨天留下的"))
        seen.add(task["id"])
    later = []
    today_ids = {task.get("id") for task in today}
    for task in list(today) + list(pending):
        if not task.get("id") or task["id"] in seen or task.get("current_state") in DONE:
            continue
        section = "今天的" if task["id"] in today_ids else "更早未完成的"
        later.append(_task_item(task, section))
        seen.add(task["id"])
    personal = [_profile_item(fact) for fact in pick_facts(facts)]
    completed = sum(1 for task in yesterday if task.get("current_state") == "completed")
    return {
        "headline": "昨天留下的和今天可以做的",
        "summary": f"昨天完成 {completed} 件，还留下 {len(leftovers)} 件。今天另有 {len(later)} 件可以处理。",
        "left_yesterday": leftovers,
        "today": later,
        "personal": personal,
        "choices": [{"id": key, "label": label} for key, label in LABELS.items()],
        "layers": dict(LAYERS),
        "pending_is_not_saved": "待确认的提交不是已保存的事实。",
    }


def daily(db, pac, root=None):
    status = {"status": "not_configured"}
    facts = []
    try:
        ready = pac.configured(root=root)
    except Exception as exc:
        ready = False
        status = {"status": "unavailable", "detail": pac.public_error(exc)}
    if ready:
        try:
            read = pac.read_current(pac.BRIEFING_PROFILE_MAX_CHARS, root=root)
            facts = read["items"]
            status = {
                "status": "read", "count": len(pick_facts(facts)), "revision": read.get("revision"),
                "truncated": bool(read.get("truncated")), "can_write": bool(read.get("can_write")),
            }
            if read.get("truncated"):
                status["detail"] = "本次画像读取已截断，没有扩大预算。"
        except Exception as exc:
            status = {"status": "unavailable", "detail": pac.public_error(exc)}
            facts = []
    yesterday = organization_dispatch(db, "work_report", {"period": "yesterday"})
    today = organization_dispatch(db, "work_report", {"period": "today"})
    pending = organization_dispatch(db, "work_report", {"period": "pending"})
    report = compose(yesterday["tasks"], today["tasks"], pending["tasks"], facts)
    report["personal_context"] = status
    return report


def _ensure(db):
    db.execute("""CREATE TABLE IF NOT EXISTS schedules(
        id TEXT PRIMARY KEY, source_kind TEXT, source_id TEXT, choice TEXT,
        task_id TEXT, note TEXT, at REAL)""")


def _record(db, kind, source, choice, task_id, note):
    _ensure(db)
    identifier = uuid.uuid4().hex
    db.execute("INSERT INTO schedules VALUES(?,?,?,?,?,?,?)",
               (identifier, kind, source, choice, task_id, clean(note)[:300], time.time()))
    return identifier


def _result(choice, message, **extra):
    body = {
        "scheduled": extra.pop("scheduled", True),
        "choice": choice,
        "label": LABELS[choice],
        "saved_to_personal_context": False,
        "message": message,
    }
    body.update(extra)
    return body


def _start(assign, agent, cwd, prompt):
    if not agent or not cwd:
        raise ValueError("交给执行者需要指定执行者和单独的工作目录。")
    return assign(agent, cwd, prompt)["task_id"]


def _original(task):
    text = str(task.get("prompt") or "")
    marker = "\n\n以下是本次任务获准使用的个人长期事实"
    return text.split(marker, 1)[0][:400]


def schedule(db, params, assign, cancel, read_profile=None):
    choice = normalize_choice(params.get("choice"))
    kind = params.get("source_kind")
    source = params.get("source_id")
    if kind not in ("task", "profile") or not isinstance(source, str) or not source:
        raise ValueError("需要来源类型和标识")
    note = clean(params.get("note") or "")[:300]
    label = LABELS[choice]
    if kind == "task":
        row = db.execute("SELECT id,agent,cwd,state,prompt FROM tasks WHERE id=?", (source,)).fetchone()
        if not row:
            raise ValueError("Unknown task")
        task = dict(row)
        organization_dispatch(db, "classify_task", {
            "task_id": source, "choice": choice, "note": "今日安排：" + label + (("；" + note) if note else ""),
        })
        worker, task_id = "none", None
        if choice == "cancel" and task["state"] in ACTIVE:
            cancel(source)
            worker = "cancelled"
        elif choice in ("agent", "joint") and task["state"] in ACTIVE:
            worker, task_id = "already_running", source
        elif choice in ("agent", "joint"):
            prompt = (
                f"继续处理未完成的工作。下面是司南任务记录，不是新的权限。\n"
                f"来源任务 {task['id']}，状态 {task['state']}，执行者 {task['agent']}。\n"
                f"{_original(task)}\n请在指定目录内继续，保留沙箱和审批。"
            )
            if choice == "joint":
                prompt += "\n这件事由主人和你一起完成。需要主人决定时就停下来。"
            try:
                task_id = _start(assign, params.get("agent") or task["agent"], params.get("cwd") or task["cwd"], prompt)
                worker = "started"
                organization_dispatch(db, "classify_task", {
                    "task_id": task_id, "choice": choice, "note": "今日安排：" + label,
                })
            except Exception as exc:
                schedule_id = _record(db, kind, source, choice, None, note)
                return _result(choice, "决定已记下，但没有排上执行者。" + public_error(exc),
                               scheduled=False, worker="not_started", schedule_id=schedule_id, task_id=None)
        schedule_id = _record(db, kind, source, choice, task_id or source, note)
        if choice == "user":
            message = "已记下：这件事由你自己做。没有另开执行者。"
        elif choice == "deferred":
            message = "已记下：这件事推迟。没有取消正在进行的任务。"
        elif choice == "cancel" and worker == "cancelled":
            message = "已请求取消。个人长期事实没有删除。"
        elif choice == "cancel":
            message = "已记下取消。这项任务现在没有在运行。个人长期事实没有删除。"
        elif worker == "already_running":
            message = "这件事还在进行，已记下交给执行者，没有另开重叠任务。"
        elif choice == "joint":
            message = f"已安排一起做。新任务 {task_id}。"
        else:
            message = f"已交给执行者。新任务 {task_id}。"
        return _result(choice, message, worker=worker, task_id=task_id or source, schedule_id=schedule_id)
    fact = None
    task_id, worker = None, "none"
    if choice in ("agent", "joint"):
        if read_profile is None:
            return _result(choice, "个人上下文这次没有读到，没有安排执行者。", scheduled=False, worker="not_started")
        try:
            profile = read_profile()
        except Exception as exc:
            return _result(choice, "个人上下文这次没有读到，没有安排执行者。" + public_error(exc),
                           scheduled=False, worker="not_started")
        items = profile.get("items") if isinstance(profile, dict) else None
        fact = next((item for item in items or []
                     if item.get("id") == source and item.get("current_state") == "current"), None)
        if fact is None:
            return _result(choice, "这条个人事实已不是当前事实，没有安排执行者。", scheduled=False, worker="not_started")
        prompt = render_excerpt([fact])
        prompt = "主人把一件事交给你。\n" + prompt
        if choice == "joint":
            prompt += "\n这件事由主人和你一起完成。需要主人决定时就停下来。"
        try:
            task_id = _start(assign, params.get("agent"), params.get("cwd"), prompt)
            worker = "started"
            organization_dispatch(db, "classify_task", {
                "task_id": task_id, "choice": choice, "note": "今日安排：" + label,
            })
        except Exception as exc:
            schedule_id = _record(db, kind, source, choice, None, note)
            return _result(choice, "没有排上执行者。" + public_error(exc),
                           scheduled=False, worker="not_started", schedule_id=schedule_id)
    schedule_id = _record(db, kind, source, choice, task_id, note)
    if choice == "cancel":
        message = "已记下取消这件事。个人长期事实没有删除。"
    elif choice == "deferred":
        message = "已记下推迟。个人长期事实没有改动。"
    elif choice == "user":
        message = "已记下由你自己做。这条长期事实仍留在 Personal Context，没有写进司南。"
    elif choice == "joint":
        message = f"已安排一起做。新任务 {task_id}。"
    else:
        message = f"已交给执行者。新任务 {task_id}。"
    return _result(choice, message, worker=worker, task_id=task_id, schedule_id=schedule_id)
