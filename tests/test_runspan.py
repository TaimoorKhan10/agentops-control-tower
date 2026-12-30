import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree

from runspan import Span, analyze, read_log
from runspan.report import svg, table

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "runspan" / "examples"
BASE = EXAMPLES / "claude.jsonl"


def cli(*args, data=""):
    return subprocess.run([sys.executable, "-S", "-m", "runspan", *args], cwd=ROOT,
                          text=True, input=data, capture_output=True, timeout=10)


def event(key, second, start=True, name="bash"):
    kind = "function_call" if start else "function_call_output"
    return json.dumps({"type": "response_item", "timestamp": f"2026-01-01T00:00:{second}Z",
                       "payload": {"type": kind, "call_id": key, "name": name}})


def fixture(which="codex"):
    with (EXAMPLES / f"{which}.jsonl").open("rb") as stream:
        return analyze(*read_log(stream))


class Parsing(unittest.TestCase):
    def test_timestamps_and_reordered_records(self):
        start = event("a", "02.000001").replace("00:00:02.000001Z", "05:00:02.000001+05:00")
        result = analyze(*read_log([event("a", "02.003004", False), start]))
        self.assertEqual(result["covered_ms"], 3.003)

    def test_common_bad_records(self):
        data = ["", "oops", "[]", b"\xff", event("a", "02").replace("Z", ""),
                event("", "02"), event("z", "02", name=None), event("x", "04"),
                event("x", "03", False), event("y", "02", False), event("b", "02")]
        self.assertEqual(read_log(data), ([], {"invalid_records": 4, "missing_ids": 1,
                         "missing_names": 1, "clock_reversals": 1, "orphan_outputs": 1,
                         "unfinished_calls": 1}))

    def test_ambiguous_ids_excluded(self):
        data = [event("a", "01"), event("a", "02"), event("a", "03", False),
                event("b", "01"), event("b", "02", False), event("b", "03", False)]
        self.assertEqual(read_log(data), ([], {"duplicate_ids": 2}))

    def test_ignore_non_tools(self):
        rows = ['{"type":"event_msg"}', '{"type":"user","message":{"content":"hello"}}',
                '{"type":"response_item","payload":{"type":"message"}}']
        self.assertEqual(read_log(rows), ([], {}))

    def test_claude_multiple_tools_in_one_message(self):
        report = fixture("claude")
        self.assertEqual((report["calls"], report["covered_ms"], report["parallel_ms"]),
                         (4, 9000, 2000))
        self.assertEqual(report["issues"], {})

    def test_demo_includes_custom_tools(self):
        r = fixture()
        self.assertEqual([r[k] for k in ("calls", "window_ms", "summed_ms", "covered_ms",
                          "parallel_ms", "uncovered_ms", "peak")], [6, 12000, 15000, 10000, 4000, 2000, 3])
        self.assertEqual(r["groups"]["Edit"]["exclusive_ms"], 1000)
        self.assertEqual(r["groups"]["Shell"]["exclusive_ms"], 4000)
        self.assertEqual(r["issues"], {})


class Sweep(unittest.TestCase):
    def test_touching_and_zero_width_intervals(self):
        value = analyze([Span("Read", 0, 500), Span("Read", 500, 501), Span("Shell", 1, 1)])
        self.assertEqual(value["peak"], 1)
        self.assertEqual(value["covered_ms"], 0.501)
        self.assertEqual(value["parallel_ms"], 0)
        zero = analyze([Span("Read", 1, 1)])
        self.assertEqual(zero["peak"], 0)
        ElementTree.fromstring(svg(zero))

    def test_same_group_overlap(self):
        r = analyze([Span("Shell", 0, 6000), Span("Shell", 1000, 5000), Span("Read", 4000, 8000)])
        self.assertEqual(r["groups"]["Shell"], {"calls": 2, "summed_ms": 10,
                         "covered_ms": 6, "exclusive_ms": 4})
        self.assertEqual(r["parallel_ms"], 5)

    def test_random_intervals_against_per_tick_reference(self):
        rng = random.Random(42)
        for _ in range(300):
            spans = [Span(rng.choice(["Edit", "Read", "Other"]),
                          *sorted([rng.randrange(36), rng.randrange(36)]))
                     for _ in range(rng.randrange(1, 24))]
            ticks = [[s.group for s in spans if s.start <= t < s.end]
                     for t in range(min(s.start for s in spans), max(s.end for s in spans))]
            r = analyze(spans)
            self.assertEqual(r["peak"], max(map(len, ticks), default=0))
            self.assertEqual(r["summed_ms"], sum(map(len, ticks))/1000)
            self.assertEqual(r["covered_ms"], sum(map(bool, ticks))/1000)
            self.assertEqual(r["parallel_ms"], sum(len(t) >= 2 for t in ticks)/1000)
            self.assertEqual(r["uncovered_ms"], ticks.count([])/1000)
            for g, data in r["groups"].items():
                self.assertEqual(data["exclusive_ms"], sum(set(t) == {g} for t in ticks)/1000)
                self.assertEqual(data["covered_ms"], sum(g in t for t in ticks)/1000)

    def test_bad_spans_rejected(self):
        for bad in [[], [Span("Shell", 1, 0)], [Span("custom", 1, 2)]]:
            with self.assertRaises(ValueError):
                analyze(bad)


class Reports(unittest.TestCase):
    def test_sample_is_reproducible(self):
        s = svg(fixture(), demo=True)
        ElementTree.fromstring(s)
        self.assertEqual(s, (ROOT / "runspan" / "example.svg").read_text(encoding="utf-8"))

    def test_omit_private_content_from_all_formats(self):
        first = json.loads(event("private-id", "01", name="private<&>"))
        first["payload"]["arguments"] = "private-argument"
        last = json.loads(event("private-id", "02", False))
        last["payload"]["output"] = "private-result"
        r = analyze(*read_log(map(json.dumps, [first, last])))
        for out in (table(r), svg(r), json.dumps(r)):
            self.assertIn("Other", out)
            self.assertNotIn("private", out)
            self.assertNotIn("2026-01", out)

    def test_comparison_budget(self):
        args = ["--demo", "--baseline", BASE, "--json", "--max-increase-ms"]
        ok = cli(*args, "1000")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["delta"]["covered_ms"], 1000)
        self.assertEqual(cli(*args, "999").returncode, 1)
        self.assertEqual(cli("--demo", "--max-increase-ms", "1").returncode, 2)

    def test_group_check_rejects_skipped_calls_before_export(self):
        args = [BASE, "--baseline", EXAMPLES / "codex.jsonl", "--max-increase-ms", "0"]
        self.assertEqual(cli(*args).returncode, 0)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "timeline.svg"
            result = cli(*args, "--require-matching-groups", "--json", "--svg", target)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertFalse(target.exists())
            self.assertIn("Read 2 -> 1", result.stderr)
            self.assertIn("Shell 2 -> 1", result.stderr)

    def test_group_check_same_total_changed_mix_and_partial_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "baseline.jsonl"
            path.write_text(event("a", "01") + "\n" + event("a", "02", False))
            args = ["-", "--baseline", path, "--require-matching-groups"]
            def candidate(name):
                return event("b", "01", name=name) + "\n" + event("b", "03", False)

            mismatch = cli(*args, data=candidate("private-tool"))
            self.assertEqual(mismatch.returncode, 2)
            self.assertIn("Other 0 -> 1", mismatch.stderr)
            self.assertNotIn("private", mismatch.stdout + mismatch.stderr)
            self.assertEqual(cli(*args, data=candidate("shell")).returncode, 0)
            self.assertEqual(cli(*args, "--max-increase-ms", "0", data=candidate("shell")).returncode, 1)
            self.assertEqual(cli(*args, data=candidate("shell") + "\nbad").returncode, 2)
            self.assertEqual(cli("--demo", "--require-matching-groups").returncode, 2)

    def test_partial_and_strict_modes(self):
        sample = BASE.read_text() + "bad record\n"
        self.assertEqual(cli("-", data=sample).returncode, 0)
        self.assertEqual(cli("-", "--strict", data=sample).returncode, 2)
        self.assertEqual(cli("-", "--baseline", BASE, "--max-increase-ms", "0",
                             data=sample).returncode, 2)
        self.assertEqual(cli("-", data="{}").returncode, 2)

    def test_bad_baseline_in_strict_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "bad.jsonl"
            f.write_text(BASE.read_text() + "bad record\n")
            error = cli("--demo", "--baseline", f, "--strict")
            self.assertEqual(error.returncode, 2)
            self.assertIn("baseline_issues", error.stderr)

    def test_keep_existing_files_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "report.svg"
            f.write_text("keep")
            self.assertEqual(cli("--demo", "--svg", f).returncode, 2)
            self.assertEqual(f.read_text(), "keep")
