"""Synthetic, isolated trials for the paired timing command."""

import json
from math import comb
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from runspan.paired import median_interval

ROOT = Path(__file__).resolve().parents[1]


def cli(*args):
    return subprocess.run([sys.executable, "-S", "-m", "runspan.paired", *args],
                          cwd=ROOT, capture_output=True, text=True, timeout=10)


def tape(duration, name="canary-tool"):
    return json.dumps({"format": "replayd.flight/1", "calls": [
        {"kind": "tool", "name": name, "start_us": 17, "duration_us": duration,
         "result": "canary-result"}]})


class PairedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.a, self.b = (Path(temp.name) / side for side in ("old", "new"))
        self.a.mkdir()
        self.b.mkdir()
        # Deliberately write in a different order. Median of deltas is 1,
        # while subtracting the two marginal medians gives 2.
        for name, before, after in (("z", 100, 101), ("a", 10, 12), ("b", 1, 1)):
            key = f"canary-{name}.json"
            (self.a / key).write_text(tape(before))
            (self.b / key).write_text(tape(after))

    def run_pairs(self, code, *options):
        proc = cli(self.a, self.b, "--json", *options)
        self.assertEqual(proc.returncode, code, proc.stderr)
        self.assertNotIn("canary", proc.stdout + proc.stderr)
        if code == 2:
            self.assertEqual(proc.stdout, "")
            return proc.stderr
        return json.loads(proc.stdout)

    def test_exact_interval_boundaries(self):
        for n in range(3, 101):
            bounds = median_interval(list(range(n)))
            if n < 6:
                self.assertIsNone(bounds)
                continue
            lo, hi = bounds
            self.assertEqual(hi, n - 1 - lo)
            tail = sum(comb(n, i) for i in range(lo + 1))
            self.assertLessEqual(40 * tail, 2**n)
            self.assertGreater(40 * (tail + comb(n, lo + 1)), 2**n)
        self.assertEqual(median_interval([0] * 1000), [0, 0])

    def test_sorted_pairs_and_gate_equality(self):
        report = self.run_pairs(0, "--max-median-increase-us", "1", "--max-pair-increase-us", "2")
        self.assertEqual(report["median_increase_us"], 1)
        self.assertEqual(report["worst_increase_us"], 2)
        self.assertIsNone(report["median_interval_95_us"])
        self.assertEqual([t["baseline_us"] for t in report["trials"]], [10, 1, 100])
        result = self.run_pairs(1, "--max-median-increase-us", "0", "--max-pair-increase-us", "1")
        self.assertEqual(result["violations"], ["median", "worst"])

    def test_half_microsecond_median(self):
        (self.a / "four.json").write_text(tape(3))
        (self.b / "four.json").write_text(tape(1))
        result = self.run_pairs(1, "--max-median-increase-us", "0")
        self.assertEqual(result["median_increase_us"], 0.5)

    def test_mismatched_names_and_too_few_trials(self):
        (self.a / "canary-z.json").unlink()
        self.assertIn("filenames", self.run_pairs(2))
        (self.b / "canary-z.json").unlink()
        self.assertIn("three", self.run_pairs(2))

    def test_rejects_changed_work_and_invalid_pairs(self):
        for value in (tape(100, "bash"), "canary-failure", "{}", tape(-1)):
            (self.b / "canary-z.json").write_text(value)
            self.assertIn("pair 3", self.run_pairs(2))
        (self.b / "canary-z.json").write_text(tape(100))
        (self.a / "canary-b.json").write_text(tape(1, "read"))
        self.assertIn("pair 2", self.run_pairs(2))

    def test_supported_session_logs_and_partial_inputs(self):
        for source in ("claude.jsonl", "codex.jsonl"):
            sample = (ROOT / "runspan" / "examples" / source).read_bytes()
            for root in (self.a, self.b):
                (root / source).write_bytes(sample)
            self.run_pairs(0)
            (self.a / source).write_bytes(sample + b"\ninvalid\n")
            self.assertIn("incomplete", self.run_pairs(2))
            (self.a / source).write_bytes(sample)

    def test_rejects_reused_files(self):
        self.assertEqual(cli(self.a, self.a).returncode, 2)
        link = self.b / "canary-a.json"
        link.unlink()
        link.hardlink_to(self.a / link.name)
        self.assertIn("distinct", self.run_pairs(2))

    @unittest.skipIf(sys.platform == "win32", "symlinks may need privileges")
    def test_rejects_symlinked_trials(self):
        link = self.b / "canary-a.json"
        link.unlink()
        link.symlink_to(self.a / link.name)
        self.assertIn("regular files", self.run_pairs(2))

    def test_demo_identifies_lost_overlap(self):
        check = cli("--demo", "--json", "--max-median-increase-us", "0", "--max-pair-increase-us", "1000")
        self.assertEqual(check.returncode, 1)
        result = json.loads(check.stdout)
        self.assertEqual(result["violations"], ["worst"])
        self.assertEqual(result["median_increase_us"], 0)
        self.assertEqual(result["trials"][-1]["delta_us"],
                         {"covered": 15000, "window": 15000, "parallel": -15000, "summed": 0})
        self.assertIn("7 pairs", cli("--demo").stdout)

    def test_invalid_budgets_and_paths(self):
        self.run_pairs(2, "--max-pair-increase-us", "-1")
        self.run_pairs(2, "--demo")
        self.assertEqual(cli(self.a).returncode, 2)
