"""Codex app-server stdio protocol, scoped to one turn per worker."""
import json


class Turn:
    def __init__(self, pipe, task):
        self.pipe = pipe
        self.task = task
        self.thread = task["session"]
        self.finished = False
        self.write({"id": 1, "method": "initialize", "params": {
            "clientInfo": {"name": "navis", "version": "0.2.0"},
            "capabilities": {}}})

    def write(self, obj):
        self.pipe.write((json.dumps(obj) + "\n").encode())
        self.pipe.flush()

    def decision(self, native, choice):
        self.write({"id": json.loads(native), "result": {"decision": choice}})

    def consume(self, obj, request):
        method = obj.get("method")
        params = obj.get("params", {})
        if method and "id" in obj:
            if method in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval"):
                request(obj["id"], method, params)
            else:
                self.write({"id": obj["id"], "error": {"code": -32601, "message": "Unsupported host request"}})
            return {}
        if "error" in obj:
            self.finished = True
            return {"type": "turn.failed", "error": obj["error"]}
        if obj.get("id") == 1:
            self.write({"method": "initialized"})
            options = {"cwd": self.task["cwd"], "approvalPolicy": "on-request", "sandbox": "workspace-write"}
            if self.thread:
                options["threadId"] = self.thread
            self.write({"id": 2, "method": "thread/resume" if self.thread else "thread/start", "params": options})
        elif obj.get("id") == 2:
            self.thread = obj["result"]["thread"]["id"]
            self.write({"id": 3, "method": "turn/start", "params": {"threadId": self.thread,
                        "input": [{"type": "text", "text": self.task["prompt"]}]}})
            return {"type": "thread.started", "thread_id": self.thread}
        elif method == "item/completed":
            item = params["item"]
            if item["type"] == "agentMessage":
                return {"type": "item.completed", "item": {"type": "agent_message", "text": item["text"]}}
            return {"type": "progress", "message": item["type"]}
        elif method == "turn/completed":
            self.finished = True
            turn = params["turn"]
            return {"type": "turn.completed" if turn["status"] == "completed" else "turn.failed", "error": turn.get("error")}
        return {}
