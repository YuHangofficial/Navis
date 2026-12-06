import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from privacy import clean


class Redaction(unittest.TestCase):
    def test_quoted_field_preserves_json(self):
        payload = {"client_secret": 'example "quoted", multi word', "status": "ok"}
        self.assertEqual(json.loads(clean(json.dumps(payload))),
                         {"client_secret": "[redacted]", "status": "ok"})

    def test_overlapping_configured_values(self):
        with patch("privacy.KEYS", {"example-prefix", "example-prefix-suffix"}):
            self.assertEqual(clean("example-prefix-suffix"), "[redacted]")

    def test_forms(self):
        token = "example-sensitive-value"
        for text in ("Authorization: Bearer "+token, "refresh_token="+token,
                     json.dumps({"apiKey":token}), "password: "+token):
            self.assertNotIn(token, clean(text))
        with patch("privacy.KEYS", {token}):
            self.assertNotIn(token,clean("arbitrary context "+token))

    def test_persistence_and_error(self):
        token = "sk-" + "synthetic_only_987654321"
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ,NAVIS_DATA=temp)
            result = subprocess.run([sys.executable,"-c",
                "import gateway,sys; gateway.event('unit','diagnostic',sys.stdin.read())"],
                env=env,input=token,capture_output=True,text=True,check=True)
            self.assertNotIn(token,result.stderr)
            db = sqlite3.connect(Path(temp)/"tasks.db")
            self.assertEqual(db.execute("SELECT body FROM events").fetchone()[0],"[redacted]")
            db.close()
            result = subprocess.run([sys.executable,"gateway.py","get_task_result"],
                env=env,input=json.dumps({"task_id":token}),capture_output=True,text=True)
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn(token,result.stderr+result.stdout)


if __name__ == "__main__":
    unittest.main()
