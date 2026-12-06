import tempfile
import unittest
from pathlib import Path

from deepseek_adapter import command, outcome
from registry import AGENTS


class AdapterTests(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(AGENTS["grok-bot"].protocol, "BLOCKED_UNSUPPORTED_INTERFACE")
        self.assertTrue(AGENTS["grok-build"].native_resume)
        self.assertFalse(AGENTS["deepseek"].native_resume)

    def test_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            node, entry = Path(tmp, "node.exe"), Path(tmp, "bin.js")
            node.touch()
            entry.touch()
            prompt = 'Review "A & B"\n保留原文'
            self.assertEqual(command(node, entry, prompt),
                             ([str(node), str(entry), "--profile", "headless", prompt], ""))
            for task, session in [("--dump-config", None), (" ", None), ("go", "prior")]:
                with self.subTest(task=task), self.assertRaises(ValueError):
                    command(node, entry, task, session)
            entry.unlink()
            with self.assertRaises(ValueError):
                command(node, entry, prompt)

    def test_outcomes(self):
        for code, output, expected in [
            (None, "partial", ("running", "")),
            (1, "partial", ("failed", "")),
            (0, "\n", ("unknown", "")),
            (0, "answer\n", ("completed", "answer")),
        ]:
            with self.subTest(code=code, output=output):
                self.assertEqual(outcome(code, output), expected)
