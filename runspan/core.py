"""Read tool boundaries only. Durations are integer microseconds until export."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
import json

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_GROUPS = {
    "Model": set(),
    "Shell": {"bash", "shell", "shell_command", "exec_command", "local_shell"},
    "Read": {"read", "read_file", "view_image", "list_dir", "ls"},
    "Search": {"grep", "glob", "search", "websearch", "web_search", "webfetch"},
    "Edit": {"apply_patch", "edit", "write", "multiedit", "notebookedit"},
    "Agent": {"agent", "task", "spawn_agent", "wait_agent", "send_message"},
}


@dataclass(frozen=True)
class Span:
    group: str
    start: int
    end: int


def _group(name):
    for label, aliases in _GROUPS.items():
        if name.casefold() in aliases:
            return label
    return "Other"


def _time(stamp):
    if not isinstance(stamp, str):
        raise ValueError
    dt = datetime.fromisoformat(stamp.removesuffix("Z") + ("+00:00" if stamp.endswith("Z") else ""))
    if dt.tzinfo is None:
        raise ValueError
    delta = dt.astimezone(timezone.utc) - _EPOCH
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def _events(row):
    """Yield (format, call id, start?, name). Skip mirrors such as Codex event_msg."""
    if row.get("type") == "response_item":
        payload = row.get("payload")
        if not isinstance(payload, dict):
            raise ValueError
        kind = payload.get("type")
        if kind in ("function_call", "custom_tool_call"):
            yield "codex", payload.get("call_id"), True, payload.get("name")
        elif kind in ("function_call_output", "custom_tool_call_output"):
            yield "codex", payload.get("call_id"), False, None
    elif row.get("type") in ("assistant", "user"):
        msg = row.get("message")
        if not isinstance(msg, dict):
            raise ValueError
        blocks = msg.get("content")
        if isinstance(blocks, str):
            return
        if not isinstance(blocks, list):
            raise ValueError
        for block in blocks:
            if not isinstance(block, dict):
                raise ValueError
            if block.get("type") == "tool_use":
                yield "claude", block.get("id"), True, block.get("name")
            elif block.get("type") == "tool_result":
                yield "claude", block.get("tool_use_id"), False, None


def _flight(row):
    """Extract only the timing projection of a single replayd.flight/1 record."""
    calls = row.get("calls")
    if not isinstance(calls, list) or not 1 <= len(calls) <= 1000:
        raise ValueError("invalid flight call count")
    spans = []
    previous = 0
    for call in calls:
        if not isinstance(call, dict):
            raise ValueError("invalid flight event")
        kind, name = call.get("kind"), call.get("name")
        start, duration = call.get("start_us"), call.get("duration_us")
        if (kind not in ("tool", "model") or not isinstance(name, str) or not name.strip()
                or any(type(v) is not int or not 0 <= v <= 9007199254740
                       for v in (start, duration)) or start < previous):
            raise ValueError("invalid flight timing or label")
        previous = start
        group = "Model" if kind == "model" else _group(name)
        spans.append(Span(group, start, start + duration))
    return sorted(spans, key=lambda s: (s.start, s.end))


def read_log(lines):
    """Pair IDs even when results are interleaved. Never pair ambiguous duplicates."""
    pairs = defaultdict(lambda: [[], []])
    issues = Counter()
    flight = None
    records = 0
    for line in lines:
        if not line.strip():
            continue
        row = None
        records += 1
        if flight is not None:
            raise ValueError("use one flight per file")
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError
            if row.get("format") == "replayd.flight/1":
                if records != 1:
                    raise ValueError
                flight = _flight(row)
                continue
            events = list(_events(row))
            if not events:
                continue
            at = _time(row.get("timestamp"))
        except (ValueError, TypeError, OverflowError, RecursionError):
            if isinstance(row, dict) and row.get("format") == "replayd.flight/1":
                raise ValueError("invalid or mixed flight recording") from None
            issues["invalid_records"] += 1
            continue
        for source, key, start, name in events:
            if not isinstance(key, str) or not key.strip():
                issues["missing_ids"] += 1
                continue
            if start and (not isinstance(name, str) or not name.strip()):
                issues["missing_names"] += 1
                continue
            pairs[source, key][0 if start else 1].append((at, _group(name) if start else None))

    if flight is not None:
        return flight, {}
    spans = []
    for starts, ends in pairs.values():
        if len(starts) > 1 or len(ends) > 1:
            issues["duplicate_ids"] += 1
        elif not starts:
            issues["orphan_outputs"] += 1
        elif not ends:
            issues["unfinished_calls"] += 1
        elif ends[0][0] < starts[0][0]:
            issues["clock_reversals"] += 1
        else:
            spans.append(Span(starts[0][1], starts[0][0], ends[0][0]))
    return sorted(spans, key=lambda s: (s.start, s.end)), dict(sorted(issues.items()))


def _ms(us):
    return round(us / 1000, 3)


def analyze(spans, issues=None):
    """Sweep half-open intervals. Tied starts and ends share a single boundary."""
    if not spans:
        raise ValueError("no complete supported calls with timezone-aware timestamps")
    edges = defaultdict(Counter)
    totals = defaultdict(Counter)
    for span in spans:
        if span.end < span.start:
            raise ValueError("end precedes start")
        if span.group not in _GROUPS and span.group != "Other":
            raise ValueError("unknown group")
        edges[span.start][span.group] += 1
        edges[span.end][span.group] -= 1
        totals[span.group]["count"] += 1
        totals[span.group]["sum"] += span.end - span.start

    first = prev = min(edges)
    active = Counter()
    covered = parallel = peak = 0
    segments = []
    for at in sorted(edges):
        length = at - prev
        if length:
            count = sum(active.values())
            groups = [g for g in active if active[g]]
            segments.append({"start_ms": _ms(prev-first), "end_ms": _ms(at-first),
                             "active": count, "groups": sorted(groups)})
            peak = max(count, peak)
            if count:
                covered += length
            if count > 1:
                parallel += length
            for group in groups:
                totals[group]["covered"] += length
                if len(groups) == 1:
                    totals[group]["exclusive"] += length
        active.update(edges[at])
        prev = at

    return {
        "calls": len(spans), "window_ms": _ms(prev-first),
        "summed_ms": _ms(sum(v["sum"] for v in totals.values())),
        "covered_ms": _ms(covered), "parallel_ms": _ms(parallel),
        "uncovered_ms": _ms(prev-first-covered), "peak": peak,
        "groups": {
            g: {"calls": v["count"], "summed_ms": _ms(v["sum"]),
                "covered_ms": _ms(v["covered"]), "exclusive_ms": _ms(v["exclusive"])}
            for g, v in sorted(totals.items())
        },
        "issues": issues or {}, "segments": segments,
    }


def group_count_changes(baseline, candidate):
    """Describe only fixed group labels and counts, in baseline-to-candidate order."""
    before, after = baseline["groups"], candidate["groups"]
    changes = []
    for group in sorted(before.keys() | after.keys()):
        old = before.get(group, {}).get("calls", 0)
        new = after.get(group, {}).get("calls", 0)
        if old != new:
            changes.append(f"{group} {old} -> {new}")
    return changes
