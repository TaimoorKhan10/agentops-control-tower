"""Make a local SVG summary of one AgentOps or replayd trace. Python 3.10+."""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from pathlib import Path
from xml.etree import ElementTree as ET


DEMO = {
    "status": "success",
    "latency_ms": 3880,
    "tool_calls": [
        {"name": "lookup_order", "latency_ms": 180, "status": "success"},
        {"name": "fetch_policy", "latency_ms": 2150, "status": "timeout"},
        {"name": "fetch_policy", "latency_ms": 420, "status": "success"},
        {"name": "escalate", "latency_ms": 310, "status": "success"},
    ],
}

COLORS = {
    "success": "#166a55", "error": "#b53532", "timeout": "#b53532",
    "failed": "#b53532", "captured": "#475a7b", "unknown": "#586271",
}
FAILED = {"error", "timeout", "failed"}


def _latency(record):
    value = record.get("latency_ms")
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError("expected a non-negative integer latency_ms or null")
    return value


def _status(record):
    value = record.get("status")
    if value is None:
        return "unknown"
    if not isinstance(value, str) or value not in COLORS:
        raise ValueError("unsupported status")
    return value


def _label(name: str) -> str:
    # Limit the width and strip directional controls before placing text in SVG.
    label = ""
    width = 0
    for char in name:
        char = char if char.isprintable() else "?"
        width += 2 if unicodedata.east_asian_width(char) in ("F", "W") else 1
        if width > 23:
            return label + "…"
        label += char
    return label


def _ms(value) -> str:
    if value is None:
        return "—"
    if value > 99_999_999:
        return ">99M ms"
    return f"{value:,} ms"


def render_card(trace: dict, *, show_tools: bool = False) -> str:
    """Allowlist display fields. Never serialize the full trace into SVG or metadata."""
    if not isinstance(trace, dict) or "tool_calls" not in trace:
        raise ValueError("expected a single trace object with tool_calls")
    calls = trace["tool_calls"]
    if calls is None:
        calls = []
    if not isinstance(calls, list):
        raise ValueError("expected a tool_calls array")
    state = _status(trace)
    duration = _latency(trace)
    aliases = {}
    rows = []
    for call in calls:
        if not isinstance(call, dict):
            raise ValueError("each call must be an object")
        name = call.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("each call needs a nonempty tool name")
        alias = aliases.setdefault(name, f"Tool {len(aliases) + 1:02d}")
        rows.append((_label(name) if show_tools else alias, _status(call), _latency(call)))

    failures = sum(status in FAILED for _, status, _ in rows)
    reported = any(status in FAILED or status == "success" for _, status, _ in rows)
    max_ms = max((ms for _, _, ms in rows if ms is not None), default=0)
    size = 245 + 48 * max(1, len(rows))
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", width="920",
                      height=str(size), viewBox=f"0 0 920 {size}", role="img",
                      attrib={"aria-labelledby": "title desc"})
    ET.SubElement(root, "title", id="title").text = f"Agent trace · {state}"
    ET.SubElement(root, "desc", id="desc").text = (
        f"Recorded calls: {len(rows)}. Known failures: {failures}. "
        "Bars compare individual call durations."
    )

    def rect(x, y, width, height, color, radius=0):
        ET.SubElement(root, "rect", x=str(x), y=str(y), width=str(width),
                      height=str(height), fill=color, rx=str(radius))

    def text(x, y, label, font=16, color="#172235", weight=500, end=False, mono=False):
        attrs = {
            "font-family": "monospace" if mono else "system-ui, sans-serif",
            "font-weight": str(weight), "font-size": str(font),
            "text-anchor": "end" if end else "start",
        }
        node = ET.SubElement(root, "text", attrs, x=str(x), y=str(y), fill=color)
        node.text = label

    rect(0, 0, 920, size, "#f0f4fa", 14)
    rect(0, 0, 920, 67, "#13233d", 14)
    rect(0, 48, 920, 19, "#13233d")
    for i, height in enumerate([10, 25, 17]):
        rect(30 + 8 * i, 45 - height, 5, height, "#9bceff", 2)
    text(69, 41, "AgentOps   /   Trace card", 20, "#ffffff", 650)
    text(890, 40, "Tools visible" if show_tools else "Tool names hidden",
         15, "#c1d0e4", end=True)

    for x, title, value, color in [
        (30, "RUN STATUS", state.upper(), COLORS[state]),
        (270, "ELAPSED", _ms(duration), "#13233d"),
        (524, "TOOL CALLS", str(len(rows)), "#13233d"),
        (714, "KNOWN FAILURES", str(failures) if reported else "—", "#b53532" if failures else "#13233d"),
    ]:
        text(x, 99, title, 13, "#53647c", 650)
        text(x, 134, value, 25, color, 700)
    rect(26, 156, 868, 1, "#c9d3e0")
    for x, title in [(30, "STEP"), (104, "TOOL"), (404, "STATUS"),
                     (545, "RELATIVE DURATION"), (889, "TIME")]:
        text(x, 185, title, 13, "#53647c", 650, end=(x == 889))
    if not rows:
        text(30, 224, "No recorded tool calls", 17)
    for i, (name, status, ms) in enumerate(rows):
        y = 223 + 48 * i
        color = COLORS[status]
        rect(23, y - 27, 874, 42, "#ffebe8" if status in FAILED else "#ffffff", 6)
        text(32, y, f"{i + 1:02d}", 15, "#53647c", mono=True)
        text(104, y, name, 17, mono=True)
        text(404, y, status, 16, color, 650)
        if ms is not None:
            rect(545, y - 12, 206, 9, "#dfe7f0", 4)
            if ms:
                rect(545, y - 12, max(2, round(206 * ms / max_ms)), 9, color, 4)
        text(889, y, _ms(ms), 15, end=True, mono=True)
    text(30, size - 18, "Bars scale to the slowest call. A dash means data was unavailable.",
         14, "#53647c")
    ET.indent(root)
    return ET.tostring(root, encoding="unicode") + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", nargs="?", help="one trace JSON, or - for standard input")
    parser.add_argument("--demo", action="store_true", help="use a synthetic timeout and retry")
    parser.add_argument("--show-tools", action="store_true", help="show actual tool names")
    parser.add_argument("-o", "--output", type=Path, help="write a new SVG instead of stdout")
    args = parser.parse_args(argv)
    if bool(args.trace) == args.demo:
        parser.error("provide one trace or --demo")
    try:
        if args.demo:
            trace = DEMO
        elif args.trace == "-":
            trace = json.load(sys.stdin)
        else:
            trace = json.loads(Path(args.trace).read_text(encoding="utf-8-sig"))
        card = render_card(trace, show_tools=args.show_tools or args.demo)
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="\n") as file:
                file.write(card)
        else:
            sys.stdout.buffer.write(card.encode("utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
