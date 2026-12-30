"""Run with python -m runspan from the repository root."""

import argparse
import json
from pathlib import Path
import sys

from .core import analyze, group_count_changes, read_log
from .report import compare, svg, table


def measure(path):
    if path == "-":
        return analyze(*read_log(sys.stdin.buffer))
    with Path(path).open("rb") as stream:
        return analyze(*read_log(stream))


def main():
    parser = argparse.ArgumentParser(description="Profile tool overlap in local coding sessions.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("session", nargs="?", help="Codex or Claude Code JSONL or replayd flight path, or - for stdin")
    source.add_argument("--demo", action="store_true", help="use the synthetic Codex fixture")
    parser.add_argument("--baseline", type=Path, help="compare against a second session file")
    parser.add_argument("--max-increase-ms", type=int, help="allowed increase in covered ms")
    parser.add_argument("--require-matching-groups", action="store_true",
                        help="require complete inputs and equal call counts per group")
    parser.add_argument("--strict", action="store_true", help="reject incomplete or malformed data")
    parser.add_argument("--json", action="store_true", help="print machine-readable data")
    parser.add_argument("--svg", type=Path, help="write a new timeline file for the current session")
    args = parser.parse_args()
    limit = args.max_increase_ms
    if limit is not None and (not args.baseline or limit < 0):
        parser.error("--max-increase-ms requires --baseline and a nonnegative budget")
    if args.require_matching_groups and not args.baseline:
        parser.error("--require-matching-groups requires --baseline")
    path = Path(__file__).parent / "examples" / "codex.jsonl" if args.demo else args.session
    try:
        result = measure(path)
        if args.baseline:
            base = measure(args.baseline)
            result["delta"] = compare(result, base)
            result["baseline_issues"] = base["issues"]
    except (OSError, ValueError) as error:
        parser.error("cannot read session file" if isinstance(error, OSError) else str(error))
    for key in ("issues", "baseline_issues"):
        if result.get(key):
            print(f"runspan: {key} {result[key]}", file=sys.stderr)
            if args.strict or args.require_matching_groups or limit is not None:
                return 2
    if args.require_matching_groups:
        changes = group_count_changes(base, result)
        if changes:
            print("runspan: call counts by group differ: " + ", ".join(changes), file=sys.stderr)
            return 2
    if args.svg:
        try:
            with args.svg.open("x", encoding="utf-8", newline="\n") as out:
                out.write(svg(result, args.demo))
        except FileExistsError:
            parser.error("output already exists, choose a new filename")
        except OSError:
            parser.error("cannot write timeline")
    print(json.dumps(result, sort_keys=True, indent=2) if args.json else table(result))
    if limit is not None and result["delta"]["covered_ms"] > limit:
        print("runspan: covered time exceeded the regression budget", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
