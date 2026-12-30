# Runspan

[**Launch Runspan**](https://runspan.publicmug1.chatgpt.site/) · [Offline ZIP](https://runspan.publicmug1.chatgpt.site/runspan.zip) · [Browser walkthrough](web/)

Measure overlapping calls in local Codex and Claude Code logs or a replayd flight recording. Runspan reads JSONL, matches calls to results and draws the periods when at least one call was outstanding. It uses the Python standard library and works offline.

![Six calls totaling 15 seconds cover 10 of the 12 seconds in this synthetic session. Three calls overlap at the peak.](example.svg)

The shell accounts for **8 seconds** in this example, but it is the only active group for just **4 seconds**. Search runs entirely alongside other calls. The two-second gap from 6 to 8 has no observed tool activity. The log alone cannot explain the gap.

## Try it

In the browser, choose **Compare** and select **Sequential review**. The same 27 synthetic calls take 89.1 seconds back to back and span 48 seconds in the parallel example. Switch to **Codex fixture** to reproduce the six calls above.

### Python CLI

Run from the repository root with Python 3.10 or newer. Both examples use synthetic data.

```bash
git clone https://github.com/TaimoorKhan10/agentops-control-tower.git
cd agentops-control-tower
python -m runspan --demo --svg timeline.svg
python -m runspan runspan/examples/claude.jsonl --json
```

For your own session, pass a local file path or pipe one JSONL stream to `python -m runspan -`. The SVG exporter creates a new file and refuses to overwrite existing files. Its lanes show the union of each group's intervals. The top line counts outstanding calls, including simultaneous calls within a single group.

## Compare two runs

Use the same workload and collection method for both runs. The following fixtures deliberately have different timings to demonstrate a failing check.

```bash
python -m runspan runspan/examples/codex.jsonl \
  --baseline runspan/examples/claude.jsonl --max-increase-ms 500
```

Covered time goes from 9,000 to 10,000 ms. The 1,000 ms increase exceeds the budget, so this command exits **1**. A budget of 1,000 passes. Omit the budget to print changes without enforcing a limit. Use `--json` for relative segments, per-group data and a `delta` object (current minus baseline). The SVG always shows the current run.

| Exit | Meaning |
| --- | --- |
| 0 | Report generated. Check stderr or the JSON issue counts for partial input. |
| 1 | Increase in covered time exceeded the budget. |
| 2 | Bad arguments, file error, no usable pairs, or invalid data in strict mode. |

`--strict` rejects either input if there are detected issues. A timing budget implies strict mode. Single runs are noisy. Repeat a workload before attributing a timing change to a code change.

### Check for skipped work

A faster run may have skipped a step. In this synthetic comparison, covered time falls by one second, but the candidate makes one fewer read and one fewer shell call.

```bash
python -S -m runspan runspan/examples/claude.jsonl \
  --baseline runspan/examples/codex.jsonl --max-increase-ms 0 \
  --require-matching-groups
```

The timing budget alone passes. With `--require-matching-groups`, the command prints `Read 2 -> 1, Shell 2 -> 1` on stderr and exits **2** before writing JSON or SVG. Counts run from baseline to candidate. This option requires `--baseline`, implies strict mode and applies the same group check as repeated trials. Matching counts cannot verify tool arguments, order or outcomes.

## Compare repeated trials

One slow trial can disappear in a median. Run these commands from the repository root. The first one passes and the second exits 1.

```bash
python -S -m runspan.paired --demo --max-median-increase-us 0
python -S -m runspan.paired --demo --max-pair-increase-us 1000
```

The seven synthetic trials each have two 20 ms calls. The median change in covered time is zero. In pair 7, overlap drops from 15 ms to zero, increasing covered time from 25 to 40 ms. The two calls still sum to 40 ms. This example illustrates the arithmetic only.

### Use your own trials

Collect repeated measurements of the same workload against both versions. Alternate which version runs first. Give each pair matching filenames, such as `baseline/01.json` and `candidate/01.json`. Use dedicated local directories with 3 to 1,000 matched files. [Timing-only replayd exports](https://github.com/TaimoorKhan10/replayd/blob/main/docs/flight.md#share-timing-without-payloads) work here. Use the same format and instrumentation on both sides.

```bash
python -S -m runspan.paired baseline/ candidate/ --json \
  --max-median-increase-us 500 --max-pair-increase-us 5000
```

- The command reads top-level `.json` and `.jsonl` files. Pair numbers follow sorted filenames. Output omits paths, IDs and payloads. Match a reported number to your local sorted list.
- Each pair must have equal call counts per group. Missing partners, detected parsing issues, symbolic links among trial files and reused files fail with exit 2. Group counts cannot establish equivalent work. Check inputs and outcomes separately, especially when tool names are removed.
- Changes are candidate minus baseline in **microseconds**. The command takes the median of the paired changes in covered time. It exits 1 if the median or any single change exceeds its configured budget. Equality passes. Omit both limits to report only.
- The 95% interval uses [ordered paired changes](paired.py) and exact binomial tails. It assumes independent trials from the same distribution of differences. For fewer than six pairs it is unavailable (`null` in JSON). Repeated copies, shared caches and changing workloads can make the interval misleading. The limits apply to observed changes independently of that interval.

## What the numbers mean

All times come from recorded boundaries. A call can include queueing, logging delays and time spent awaiting a result. These measurements cannot establish CPU utilization, model latency, dependency order or the speedup from removing a tool.

| Field | Definition |
| --- | --- |
| Window | First matched call to last matched result. Excludes the rest of the session. |
| Sum of calls | Sum of every matched duration, counting overlap repeatedly. |
| Covered | Time with at least one outstanding call. |
| Parallel | Time with two or more outstanding calls. Included in covered time. |
| Uncovered | Window minus covered time. |
| Exclusive | Time with only the named group active. Several calls in that group may overlap. |

The [sweep](core.py) uses integer microseconds and half-open intervals. At each timestamp it applies all count changes together, so touching intervals never create a false concurrency peak. A zero-duration pair counts as a call but occupies no time. After parsing, sorting and sweeping *n* pairs costs O(*n* log *n*) time and O(*n*) space for a fixed set of groups.

## Input and privacy

**replayd flight recorder.** Open a [flight fixture](examples/flight.json) with `python -m runspan runspan/examples/flight.json --strict` or select **replayd flight** in the browser. [Record your own](https://github.com/TaimoorKhan10/replayd/blob/main/docs/flight.md) using synthetic data first. A single compact `replayd.flight/1` object contains up to 1,000 calls. Runspan validates timing fields, kinds and labels only. It uses relative integer microseconds, groups model boundaries under Model and ignores arguments, outputs, costs and error messages. Durations include failed calls. Never combine a flight and a JSONL log on the same clock.

For Codex and Claude Code, supply one session per file with timezone-aware ISO timestamps on each relevant row. Supported shapes are limited to the following records.

- [Codex fixture](examples/codex.jsonl) uses `response_item` payloads with `function_call` or `custom_tool_call` and their corresponding `_output` records, paired by `call_id`. Event mirrors are ignored.
- [Claude Code fixture](examples/claude.jsonl) uses `assistant` and `user` records containing `message.content` blocks of type `tool_use` and `tool_result`, paired by `id` and `tool_use_id`. Blocks in a single record share its timestamp.

Unrelated events and unrecognized shapes are ignored, even in strict mode. Malformed records, missing identifiers or names, duplicate IDs, unfinished calls, orphan results and reversed timestamps are counted separately. Ambiguous pairs are excluded. Log formats can change. Compare the matched call count with your source before using the figures.

Raw logs can contain credentials and private code. Keep them outside the checkout. Reports use fixed group names, counts and relative measurements. Unrecognized tool names become `Other`. Timing patterns and categories can still be sensitive, so review exports before sharing them.

## Reproduce the checks

```bash
python -S -m unittest discover -s tests -p 'test_runspan.py' -v
```

The [tests](../tests/test_runspan.py) regenerate the example SVG in memory and check interval arithmetic against a per-tick reference on 300 seeded random workloads. For timeouts, retries and error status in a single trace, use the [trace card exporter](../README.md#make-a-trace-card).
