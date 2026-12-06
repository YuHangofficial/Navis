"""Observe unsolicited Pi RPC events using a database with an unacknowledged completion."""
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time


def main():
    if not os.environ.get("NAVIS_DATA"):
        raise SystemExit("Select a separate acceptance database with NAVIS_DATA")
    root = Path(__file__).resolve().parent
    proc = subprocess.Popen(["node", str(root/"node_modules/@earendil-works/pi-coding-agent/dist/bundle/cli.js"),
                             "-e",str(root/"navis.mjs"),"--mode","rpc","--no-session"],
                            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    records = queue.Queue()
    def read():
        for line in proc.stdout:
            records.put(json.loads(line))
    threading.Thread(target=read, daemon=True).start()
    try:
        deadline = time.monotonic()+35
        while time.monotonic()<deadline:
            try:
                event = records.get(timeout=1)
            except queue.Empty:
                continue
            message = event.get("message", {})
            if event.get("type")=="message_end" and message.get("customType")=="navis-status":
                print("Pi received",message["content"])
                return
        raise SystemExit("No unsolicited Pi message observed")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__=="__main__":
    main()
