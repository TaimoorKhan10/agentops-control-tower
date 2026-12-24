"""Local report renderers. Only display fixed labels and relative measurements."""

from xml.sax.saxutils import escape

METRICS = ("window_ms", "summed_ms", "covered_ms", "parallel_ms", "uncovered_ms", "peak")
COLORS = {"Model": "#63dcec", "Read": "#88c6ff", "Search": "#b4a5ff", "Shell": "#51e1b7",
          "Edit": "#ffc57e", "Agent": "#ff9db5", "Other": "#bed0df"}


def compare(current, baseline):
    return {key: round(current[key] - baseline[key], 3) for key in METRICS}


def table(result):
    rows = [f"{result['calls']} complete calls  |  peak {result['peak']} concurrent",
            "                          ms" + ("      change" if "delta" in result else "")]
    for key in METRICS[:-1]:
        label = key.removesuffix("_ms")
        line = f"{label:<14}{result[key]:>14,.3f}"
        if "delta" in result:
            line += f"{result['delta'][key]:>+12,.3f}"
        rows.append(line)
    rows += ["", "Group      Calls    Covered ms  Exclusive ms"]
    for group, data in result["groups"].items():
        rows.append(f"{group:<10}{data['calls']:>6}{data['covered_ms']:>14,.3f}"
                    f"{data['exclusive_ms']:>14,.3f}")
    return "\n".join(rows)


def _duration(ms):
    if ms == 0:
        return "0 s"
    if ms < 1:
        return f"{round(ms * 1000)} μs"
    if ms < 1000:
        return f"{ms:.3g} ms"
    if ms >= 3_600_000:
        return f"{ms/3_600_000:.3g} h"
    return f"{ms/1000:.4g} s"


def svg(result, demo=False):
    """Render occupancy by group and the total number of outstanding calls."""
    groups = result["groups"]
    segments = result["segments"]
    window = result["window_ms"]
    height = 319 + 35 * len(groups)
    bottom = height - 54
    left, right = 147, 848
    ink, dim, accent = "#eff5fb", "#9cacc2", "#51e1b7"
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="{height}" '
             f'viewBox="0 0 1000 {height}" role="img" aria-labelledby="title desc">',
             '<title id="title">Runspan | Tool concurrency</title>',
             f'<desc id="desc">{result["calls"]} calls, peak {result["peak"]} concurrent, '
             f'{result["covered_ms"]} ms covered, {result["parallel_ms"]} ms parallel.</desc>',
             f'<rect width="1000" height="{height}" rx="18" fill="#0c1320"/>']

    def label(x, y, value, size=16, color=ink, weight=500, anchor="start", mono=False):
        font = "DejaVu Sans Mono, monospace" if mono else "Arial, sans-serif"
        parts.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{color}" '
                     f'font-family="{font}" font-weight="{weight}" font-size="{size}">'
                     f'{escape(str(value))}</text>')

    def rect(x, y, w, h, color, radius=0):
        parts.append(f'<rect x="{x:.3f}" y="{y}" width="{w:.3f}" height="{h}" '
                     f'rx="{radius}" fill="{color}"/>')

    def pos(ms):
        return left + (right-left) * ms / (window or 1)

    for i, width in enumerate([21, 33, 19]):
        rect(38 + i*5, 27 + 9*i, width, 5, accent, 2)
    label(95, 49, "Runspan", 28, ink, 700)
    tag = "SYNTHETIC SESSION" if demo else "SESSION"
    if result["issues"]:
        tag += "  /  PARTIAL"
    label(960, 46, f'{tag}    /    {result["calls"]} CALLS', 15, dim, anchor="end", mono=True)
    rect(38, 74, 922, 1, "#2a3647")
    for i, (key, name) in enumerate([("window", "Window"), ("summed", "Sum of calls"),
                                      ("covered", "Covered"), ("parallel", "Parallel"),
                                      ("uncovered", "Uncovered")]):
        x = 38 + 191*i
        label(x, 108, name, 17, dim)
        label(x, 146, _duration(result[key+"_ms"]), 30, accent if i == 2 else ink, 700)
    rect(38, 170, 922, 1, "#2a3647")
    for tick in range(7 if window else 1):
        at = window*tick/6
        x = pos(at)
        rect(x, 197, 1, bottom-197, "#273447")
        label(round(x), bottom+29, _duration(at), 14, dim, anchor="middle", mono=True)
    label(38, 232, "In flight", 17, dim)
    label(960, 232, f'{result["peak"]} peak', 16, ink, anchor="end", mono=True)
    points = [f"M{left} 248"]
    for s in segments:
        y = 248 - round(49*s["active"]/max(result["peak"], 1))
        points.append(f'V{y} H{pos(s["end_ms"]):.3f}')
    path = " ".join(points)
    parts.append(f'<path d="{path} V248 Z" fill="#1a4042"/>')
    parts.append(f'<path d="{path} V248" stroke="{accent}" stroke-width="2" fill="none"/>')
    for i, name in enumerate(g for g in COLORS if g in groups):
        y = 273 + 35*i
        color = COLORS[name]
        label(38, y+6, name, 17, ink, 600)
        rect(left, y-8, right-left, 16, "#1c2839", 4)
        intervals = []
        for s in segments:
            if name in s["groups"]:
                if intervals and intervals[-1][1] == s["start_ms"]:
                    intervals[-1][1] = s["end_ms"]
                else:
                    intervals.append([s["start_ms"], s["end_ms"]])
        for start, end in intervals:
            rect(pos(start), y-8, pos(end)-pos(start), 16, color, 4)
        label(960, y+6, _duration(groups[name]["covered_ms"]), 16, color, anchor="end", mono=True)
    return "\n".join(parts + ["</svg>", ""])
