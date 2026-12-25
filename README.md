# AgentOps Control Tower

Inspect tool calls in coding sessions, compare runs and investigate failures. The two command-line tools work offline with Python 3.10+ and no dependencies. The [dashboard](#explore-the-dashboard) adds a FastAPI backend and web interface.

## Runspan

[**Open the interactive profiler**](https://runspan.publicmug1.chatgpt.site/) · [Download the offline app (ZIP)](https://runspan.publicmug1.chatgpt.site/runspan.zip) · [Browser source](runspan/web/)

**How do 15 seconds of tool calls fit into a 12-second session?** Calls overlap. Runspan matches calls to results in Codex and Claude Code JSONL logs. In the Codex fixture below, tools cover 10 seconds and run concurrently for 4. Select **Codex fixture** in the browser to inspect the same timeline.

[![Runspan timeline with six tool calls, three in flight at the peak and a two-second gap](runspan/example.svg)](https://runspan.publicmug1.chatgpt.site/)

```bash
git clone https://github.com/TaimoorKhan10/agentops-control-tower.git
cd agentops-control-tower
python -m runspan --demo --svg timeline.svg
```

[Analyze a session](runspan/) · [Set a regression budget](runspan/#compare-two-runs) · [Compare repeated trials](runspan/#compare-repeated-trials) · [Inspect the sweep algorithm](runspan/core.py)

## Make a trace card

**Turn a tool trace into a diagram for a pull request or an incident review.** This run succeeded, but a timeout cost more than half its elapsed time. The retry makes the final status easy to misread.

![Synthetic trace with a 2,150 ms timeout, a successful retry and a final escalation](docs/trace-card.svg)

From the repository root, use Python 3.10 or newer. The exporter uses only the standard library. It runs offline and needs no database, model or API key.

```bash
git clone https://github.com/TaimoorKhan10/agentops-control-tower.git
cd agentops-control-tower
python trace_card.py --demo -o demo.svg
```

Open `demo.svg` in a browser. The bundled example uses synthetic data and displays its tool names. To render your own trace, save a **single** trace detail response or a [replayd](https://github.com/TaimoorKhan10/replayd) run as `trace.json`.

```bash
python trace_card.py trace.json -o review.svg
```

The exporter assigns stable aliases within each card so that repeated tools are still recognizable. It omits prompts, arguments, results, free-form errors, timestamps and run IDs. Names appear only with `--show-tools` or the demo. Review the timing, status and sequence before sharing. Keep the original trace private.

Use `-` to read JSON from standard input. Omit `-o` to print the SVG. The file writer refuses to overwrite an existing file.

### Minimal input

```json
{
  "status": "success",
  "latency_ms": 310,
  "tool_calls": [
    {"name": "search", "status": "error", "latency_ms": 140},
    {"name": "search", "status": "success", "latency_ms": 95}
  ]
}
```

Rows follow recording order. Bars compare individual call durations with the slowest call. They do not show start times or imply that calls ran sequentially. Only explicit `error`, `timeout` and `failed` statuses count as known failures. A replayd run can omit timing and per-call status. Those fields stay unknown.

To embed a saved card in a GitHub document, add the reviewed SVG to the repository and use a relative path such as `![Tool trace](docs/trace-card.svg)`.

## Explore the dashboard

The wider project is a local development dashboard with a FastAPI backend and a Next.js frontend. It includes trace detail, evaluation, human review and prompt comparison screens. The seeded examples are synthetic. The [prompt comparison service](apps/api/app/services/regression_service.py) uses deterministic mock scores, so its rankings cannot tell you which live model is better.

### API with SQLite

In a fresh Python virtual environment, start the local development server from the repository root.

```bash
cd apps/api
python -m pip install -r requirements.txt
python local_dev.py
```

The [bootstrap script](apps/api/local_dev.py) creates `agentops_dev.db` and seeds an empty database. Use a private development environment. The server binds to all interfaces by default.

- [API docs](http://localhost:8000/api/docs) and [health check](http://localhost:8000/api/v1/health)
- List traces with `GET /api/v1/traces`. Use the record's UUID in `GET /api/v1/traces/{trace_id}` for a full trace. The list view omits tool calls.

### Web app

In a second terminal, start from the repository root with Node.js and npm installed.

```bash
cd apps/web
npm ci
npm run dev
```

Open [the dashboard](http://localhost:3000/dashboard). The API client defaults to port 8000.

## Development

Run `python -S -m unittest discover -s tests` from the repository root. The tests cover overlap arithmetic, both log formats, CLI exit codes, sample rendering, payload omission, XML escaping and file handling.

[Trace schema](docs/trace-schema.md) · [Architecture](docs/architecture.md) · [Evaluation methodology](docs/evaluation-methodology.md) · [Failure taxonomy](docs/failure-taxonomy.md)
