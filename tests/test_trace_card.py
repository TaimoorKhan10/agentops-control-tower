import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from trace_card import DEMO, render_card


ROOT = Path(__file__).resolve().parents[1]


class CardTests(unittest.TestCase):
    def test_documented_demo_is_reproducible(self):
        svg = render_card(DEMO, show_tools=True)
        self.assertEqual(svg, (ROOT / "docs/trace-card.svg").read_text(encoding="utf-8"))
        self.assertIn("SUCCESS", svg)
        self.assertIn("Known failures: 1", svg)
        self.assertIn("2,150 ms", svg)

    def test_redacts_names_and_payloads(self):
        call = {"name": "private_name", "input": {"private_key": "private_value"},
                "output": "private_result", "status": "error"}
        trace = {"user_query": "private_query", "system_prompt": "private_system",
                 "final_answer": "private_answer", "model": "private_model",
                 "tool_calls": [call, call, {"name": "private_other"}]}
        svg = render_card(trace)
        self.assertNotIn("private", svg)
        self.assertEqual(svg.count("Tool 01"), 2)
        self.assertIn("Tool 02", svg)
        visible = render_card(trace, show_tools=True)
        self.assertIn("private_name", visible)
        self.assertNotIn("private_value", visible)
        self.assertNotIn("private_result", visible)

    def test_escapes_xml_and_cleans_controls(self):
        name = "a<&>\x00\u202e"
        tree = ET.fromstring(render_card({"tool_calls": [{"name": name}]}, show_tools=True))
        self.assertIn("a<&>??", list(tree.itertext()))
        self.assertTrue(all(e.tag.split("}")[-1] in {"svg", "title", "desc", "rect", "text"}
                            for e in tree.iter()))

    def test_replayd_missing_timing_and_status(self):
        svg = render_card({"status": "captured", "tool_calls": [
            {"name": "pay", "arguments": {"amount": 789}, "result": "private"}
        ]})
        self.assertIn("CAPTURED", svg)
        self.assertIn("unknown", svg)
        self.assertIn("—", svg)
        self.assertNotIn("789", svg)
        self.assertNotIn("private", svg)

    def test_zero_latency_and_no_calls(self):
        svg = render_card({"tool_calls": [{"name": "ping", "latency_ms": 0}]})
        self.assertIn("0 ms", svg)
        for value in (None, []):
            self.assertIn("No recorded tool calls", render_card({"tool_calls": value}))

    def test_invalid_trace(self):
        for value in (None, {}, {"tool_calls": {}}, {"tool_calls": [None]},
                      {"tool_calls": [{"name": "t", "latency_ms": -1}]},
                      {"tool_calls": [{"name": "t", "status": "invalid"}]}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                render_card(value)

    def test_stdin_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "review.svg"
            args = [sys.executable, str(ROOT / "trace_card.py"), "-", "-o", str(path)]
            def write():
                return subprocess.run(args, input=json.dumps(DEMO), capture_output=True, text=True)
            self.assertEqual(write().returncode, 0)
            original = path.read_bytes()
            self.assertNotIn(b"fetch_policy", original)
            self.assertEqual(write().returncode, 2)
            self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
