"""Compare repeated matched trials without printing paths or session content."""

import argparse
import json
from pathlib import Path
from statistics import median
import sys

from .core import analyze, read_log
from .report import compare

MAX_PAIRS = 1000
METRICS = ("covered_ms", "window_ms", "parallel_ms", "summed_ms")


def median_interval(ordered):
    """Tightest central order-statistic interval with at least 95% coverage.

    Under independent draws from a continuous distribution, the number of
    observations below its median is Binomial(n, 1/2). Trim both tails while
    their combined probability stays <= 1/20. Ties can make it conservative.
    """
    n = len(ordered)
    total = 1 << n
    tail = 0
    coefficient = 1
    rank = 0
    while rank < n // 2 and 40 * (tail + coefficient) <= total:
        tail += coefficient
        coefficient = coefficient * (n - rank) // (rank + 1)
        rank += 1
    if not rank:
        return None
    return [ordered[rank - 1], ordered[-rank]]


def _files(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("expected two trial directories")
    files = {}
    for item in root.iterdir():
        if item.suffix.lower() not in (".json", ".jsonl"):
            continue
        if item.is_symlink() or not item.is_file():
            raise ValueError("trial inputs must be regular files")
        files[item.name] = item
        if len(files) > MAX_PAIRS:
            raise ValueError("too many pairs")
    return files


def _read(path, seen):
    stat = path.stat()
    key = stat.st_dev, stat.st_ino
    if key in seen:
        raise ValueError("each trial must use a distinct file")
    seen.add(key)
    with path.open("rb") as stream:
        spans, issues = read_log(stream)
    if issues:
        raise ValueError("incomplete or malformed recording")
    return analyze(spans)


def directory_pairs(baseline, candidate):
    left, right = _files(baseline), _files(candidate)
    if left.keys() != right.keys():
        raise ValueError("trial filenames differ between directories")
    if len(left) < 3:
        raise ValueError("provide at least three matched trials")
    seen = set()
    for index, name in enumerate(sorted(left), 1):
        try:
            yield _read(left[name], seen), _read(right[name], seen)
        except (OSError, ValueError) as exc:
            reason = "cannot read file" if isinstance(exc, OSError) else str(exc)
            raise ValueError(f"pair {index}: {reason}") from None


def demo_pairs():
    """Two 20 ms calls per trial. Only the amount of overlap changes."""
    def trial(offset):
        calls = [{"kind": "tool", "name": "_", "start_us": t, "duration_us": 20000}
                 for t in (0, offset)]
        row = {"format": "replayd.flight/1", "projection": "timing-only", "calls": calls}
        return analyze(*read_log([json.dumps(row)]))

    for delta in (-1000, -500, 0, 0, 500, 1000, 15000):
        yield trial(5000), trial(5000 + delta)


def summarize(pairs):
    rows = []
    for index, (before, after) in enumerate(pairs, 1):
        def signature(report):
            return {group: data["calls"] for group, data in report["groups"].items()}

        if signature(before) != signature(after):
            raise ValueError(f"pair {index}: call counts by group differ")
        delta = compare(after, before)
        rows.append({"pair": index, "baseline_us": round(before["covered_ms"] * 1000),
                     "candidate_us": round(after["covered_ms"] * 1000),
                     "delta_us": {key[:-3]: round(delta[key] * 1000) for key in METRICS}})
    if not 3 <= len(rows) <= MAX_PAIRS:
        raise ValueError("expected 3 to 1000 matched trials")
    covered = sorted(row["delta_us"]["covered"] for row in rows)
    return {
        "pairs": len(rows), "trials": rows,
        "slower": sum(x > 0 for x in covered), "faster": sum(x < 0 for x in covered),
        "unchanged": covered.count(0), "median_increase_us": median(covered),
        "worst_increase_us": covered[-1], "median_interval_95_us": median_interval(covered),
    }


def table(result):
    interval = result["median_interval_95_us"]
    bounds = f"[{interval[0]}, {interval[1]}] us" if interval else "unavailable below 6 pairs"
    lines = [
        f"{result['pairs']} pairs | {result['slower']} slower | {result['faster']} faster | "
        f"{result['unchanged']} unchanged",
        f"Median covered change {result['median_increase_us']:+} us | "
        f"Worst {result['worst_increase_us']:+} us | 95% median interval {bounds}",
        "Pair   Base us    New us    Covered Δ    Parallel Δ    Sum Δ  (us)",
    ]
    for row in result["trials"]:
        d = row["delta_us"]
        lines.append(f"{row['pair']:>4}{row['baseline_us']:>10}{row['candidate_us']:>10}"
                     f"{d['covered']:>+13}{d['parallel']:>+14}{d['summed']:>+9}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", nargs="*", type=Path, metavar="DIR")
    parser.add_argument("--demo", action="store_true", help="compare seven synthetic overlap schedules")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--max-median-increase-us", type=int, help="allowed median increase in covered time")
    parser.add_argument("--max-pair-increase-us", type=int, help="allowed increase for any individual pair")
    args = parser.parse_args(argv)
    if len(args.directories) != (0 if args.demo else 2):
        parser.error("use --demo or BASELINE_DIR CANDIDATE_DIR")
    budgets = {"median": args.max_median_increase_us, "worst": args.max_pair_increase_us}
    if any(limit is not None and limit < 0 for limit in budgets.values()):
        parser.error("budgets must be nonnegative")
    try:
        result = summarize(demo_pairs() if args.demo else directory_pairs(*args.directories))
    except OSError:
        parser.error("cannot read trial directories")
    except ValueError as exc:
        parser.error(str(exc))
    result["demo"] = args.demo
    result["violations"] = [name for name, limit in budgets.items()
                            if limit is not None and result[name + "_increase_us"] > limit]
    print(json.dumps(result, sort_keys=True) if args.json else table(result))
    if result["violations"]:
        print("runspan: exceeded covered-time budget for " + ", ".join(result["violations"]), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
