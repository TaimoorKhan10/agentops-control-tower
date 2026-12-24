# Runspan for the browser

[Open the profiler](https://runspan.publicmug1.chatgpt.site/) · [Get the offline ZIP](https://runspan.publicmug1.chatgpt.site/runspan.zip) · [Python CLI](../)

## Compare the same work under two schedules

1. Open **Parallel review** and choose **Compare**, then **Sequential review**. The two synthetic sessions have the same 27 tool calls with the same durations.
2. The calls total 89.1 seconds. In the parallel schedule, 45.4 seconds have at least one outstanding call. Another 2.6 seconds have none. The window is 48 seconds. The sequential example places all 27 calls back to back.
3. Select **Exclusive**. The shell covers 26.6 seconds and runs alone for 6.9 seconds. The remaining shell activity overlaps other groups. The difference is an observation about these schedules. Dependencies may prevent a real workload from being rearranged this way.

Move the cursor over the timeline, use the arrow keys or play the session in 16 seconds. Group rows merge calls that overlap. The line above them counts each outstanding call. Switch to the replayd flight fixture to see an explicit model request overlapping a search. Compare the [flight review](https://runspan.publicmug1.chatgpt.site/flight.html) and [release benchmark](https://runspan.publicmug1.chatgpt.site/releases.html) for examples of failures that timing alone cannot explain.

## Use a local session

Open a [supported JSONL log or compact replayd flight](../#input-and-privacy) or drop it on the page. **Compare** accepts another file as the baseline. Change values are current minus baseline. The timeline and exported files always show the current session. A partial-data warning indicates records excluded from the results.

The page handles one session of up to 20 MiB and 50,000 distinct call IDs per file. For JSONL it recognizes timezone-aware ISO timestamps with a Z or a signed HH:MM offset. Unknown record types are ignored. Use the Python CLI for larger inputs or a strict CI check.

**Export** creates a full PNG timeline or a JSON report. The report includes only relative intervals, fixed group names, counts and timings. Those details can still reveal patterns. Review them before sharing.

## Run and verify locally

Open `index.html` with its neighboring scripts and stylesheet, or choose **Export**, download the ZIP and open the extracted `runspan.html`. The app does not send log contents to a server, use browser storage or load third-party libraries. For sensitive sessions, build the standalone file yourself and open it offline.

From the repository root with Python 3.10+ and Node 20+ available, run

```sh
python -S runspan/web/bundle.py runspan.html --zip
node --test runspan/web/engine.test.cjs
```

The build embeds the stylesheet and both scripts, pins the scripts by content hash and blocks network requests from the app. The tests compare the JavaScript engine against the Python CLI on both fixtures, malformed records and a deterministic 1,000-call workload.
