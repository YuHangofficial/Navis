"""Claude Code host control via the native streaming CLI."""
import json


class Turn:
    def __init__(self, pipe, task):
        self.pipe = pipe
        self.finished = False
        self.write({"type":"user","session_id":task["session"] or "",
                    "message":{"role":"user","content":task["prompt"]},"parent_tool_use_id":None})

    def write(self, obj):
        self.pipe.write((json.dumps(obj)+"\n").encode())
        self.pipe.flush()

    def decision(self, native, choice):
        request = json.loads(native)
        response = ({"behavior":"allow","updatedInput":request["input"]} if choice=="accept"
                    else {"behavior":"deny","message":"User declined this action in Navis."})
        self.write({"type":"control_response","response":{"subtype":"success",
                    "request_id":request["id"],"response":response}})

    def consume(self, obj, capture):
        if obj.get("type")=="control_request":
            request = obj["request"]
            if request.get("subtype")=="can_use_tool":
                capture({"id":obj["request_id"],"input":request.get("input",{})},
                        request.get("tool_name","tool"),request)
            else:
                self.write({"type":"control_response","response":{"subtype":"error",
                            "request_id":obj["request_id"],"error":"Unsupported host request"}})
            return {}
        self.finished = obj.get("type")=="result"
        return obj
