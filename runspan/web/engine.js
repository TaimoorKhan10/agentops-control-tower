/* Runspan · fixed-category timing only. All internal units are microseconds. */
"use strict";
const Runspan = (() => {
  const names = {
    Read: ["read", "read_file", "view_image", "list_dir", "ls"],
    Search: ["grep", "glob", "search", "websearch", "web_search", "webfetch"],
    Shell: ["bash", "shell", "shell_command", "exec_command", "local_shell"],
    Edit: ["apply_patch", "edit", "write", "multiedit", "notebookedit"],
    Agent: ["agent", "task", "spawn_agent", "wait_agent", "send_message"],
    Model: [], Other: []
  };
  const groups = Object.keys(names);
  const aliases = new Map(groups.flatMap(g => names[g].map(n => [n, g])));
  function time(value) {
    if (typeof value !== "string") return NaN;
    const match = /^(\d{4}-\d\d-\d\d)[T ]([0-2]\d:[0-5]\d:[0-5]\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)$/.exec(value);
    if (!match || +match[2].slice(0,2) > 23) return NaN;
    const day = new Date(match[1]+"T00:00:00Z");
    if (!Number.isFinite(+day) || day.toISOString().slice(0,10) !== match[1]) return NaN;
    const t = Date.parse(match[1]+"T"+match[2]+match[4])*1000 +
              Number((match[3]||"").padEnd(6,"0").slice(0,6));
    return Number.isSafeInteger(t) ? t : NaN;
  }
  function records(row) {
    if (!row || typeof row !== "object" || Array.isArray(row)) throw Error();
    if (row.type === "response_item") {
      const p = row.payload;
      if (!p || typeof p !== "object" || Array.isArray(p)) throw Error();
      if (["function_call","custom_tool_call"].includes(p.type)) return [["codex",p.call_id,true,p.name]];
      if (["function_call_output","custom_tool_call_output"].includes(p.type)) return [["codex",p.call_id,false]];
    }
    if (row.type === "assistant" || row.type === "user") {
      const blocks = row.message?.content;
      if (typeof blocks === "string") return [];
      if (!Array.isArray(blocks)) throw Error();
      const list = [];
      for (const b of blocks) {
        if (!b || typeof b !== "object" || Array.isArray(b)) throw Error();
        if (b.type === "tool_use") list.push(["claude",b.id,true,b.name]);
        if (b.type === "tool_result") list.push(["claude",b.tool_use_id,false]);
      }
      return list;
    }
    return [];
  }
  function flightSpans(calls) {
    if (!Array.isArray(calls) || !calls.length || calls.length > 1000) throw Error("Invalid flight count.");
    let previous = 0;
    return calls.map(call => {
      const {kind,name,start_us:start,duration_us:duration} = call || {};
      if (!["tool","model"].includes(kind) || typeof name !== "string" || !name.trim() ||
          ![start,duration].every(n=>Number.isSafeInteger(n) && n>=0 && n<=9007199254740) || start<previous)
        throw Error("Invalid flight timing or label.");
      previous = start;
      return {start, end:start+duration, group:kind==="model"?"Model":aliases.get(name.toLowerCase())||"Other"};
    });
  }
  function parse(text) {
    let flight=null, recordsSeen=0;
    const ids = new Map(), issues = {};
    const issue = k => { issues[k] = (issues[k] || 0) + 1; };
    for (const line of text.split("\n")) {
      if (!line.trim()) continue;
      if (flight) throw Error("Use one flight per file.");
      recordsSeen++;
      let events, at, row;
      try { row = JSON.parse(line); } catch { issue("invalid_records"); continue; }
      if (row?.format==="replayd.flight/1") {
        if (recordsSeen !== 1) throw Error("Use one flight per file.");
        flight=flightSpans(row.calls);
        continue;
      }
      try {
        events = records(row);
        if (!events.length) continue;
        at = time(row.timestamp);
        if (!Number.isFinite(at)) throw Error();
      } catch {
        issue("invalid_records");
        continue;
      }
      for (const [type,id,start,name] of events) {
        if (typeof id !== "string" || !id.trim()) { issue("missing_ids"); continue; }
        if (start && (typeof name !== "string" || !name.trim())) { issue("missing_names"); continue; }
        const key = type + "/" + id;
        const pair = ids.get(key) || {};
        const side = start ? "start" : "end";
        if (side in pair) pair.duplicate = true;
        pair[side] = at;
        if (start) pair.group = aliases.get(name.toLowerCase()) || "Other";
        ids.set(key, pair);
        if (ids.size > 50000) throw Error("Over 50,000 call IDs. Use the Python CLI for larger logs.");
      }
    }
    if (flight) return analyze(flight);
    const spans = [];
    for (const p of ids.values()) {
      if (p.duplicate) issue("duplicate_ids");
      else if (p.start === undefined) issue("orphan_outputs");
      else if (p.end === undefined) issue("unfinished_calls");
      else if (p.end < p.start) issue("clock_reversals");
      else spans.push(p);
    }
    return analyze(spans, issues);
  }
  function analyze(spans, issues = {}) {
    if (!spans.length) throw Error("No complete calls found. Choose a supported JSONL session or replayd flight.");
    let origin = Infinity, end = -Infinity, summed = 0;
    const edges = new Map(), rows = {};
    for (const {group, start, end:stop} of spans) {
      if (!groups.includes(group) || !Number.isSafeInteger(start) || !Number.isSafeInteger(stop) || stop < start)
        throw Error("Invalid interval.");
      origin = Math.min(origin,start);
      end = Math.max(end,stop);
      summed += stop - start;
      rows[group] ??= {calls:0, summed_ms:0, covered_ms:0, exclusive_ms:0};
      rows[group].calls++;
      rows[group].summed_ms += stop - start;
      for (const [t,delta] of [[start,1],[stop,-1]]) {
        if (!edges.has(t)) edges.set(t,[]);
        edges.get(t).push([group,delta]);
      }
    }
    if (!Number.isSafeInteger(summed) || !Number.isSafeInteger(end-origin))
      throw Error("Session duration out of range.");
    const counts = Object.fromEntries(groups.map(g => [g,0]));
    let last = origin, active = 0, covered = 0, parallel = 0, peak = 0;
    const segments = [];
    for (const t of [...edges.keys()].sort((a,b)=>a-b)) {
      const dt = t-last;
      if (dt > 0) {
        const live = groups.filter(g=>counts[g]>0).sort();
        segments.push({start_ms:(last-origin)/1000, end_ms:(t-origin)/1000, active, groups:live});
        if (active > 0) covered += dt;
        if (active > 1) parallel += dt;
        peak = Math.max(peak,active);
        for (const g of live) {
          rows[g].covered_ms += dt;
          if (live.length === 1) rows[g].exclusive_ms += dt;
        }
      }
      for (const [group,delta] of edges.get(t)) { counts[group] += delta; active += delta; }
      last = t;
    }
    for (const row of Object.values(rows))
      for (const key of ["summed_ms","covered_ms","exclusive_ms"]) row[key] /= 1000;
    return {calls:spans.length, window_ms:(end-origin)/1000, summed_ms:summed/1000,
      covered_ms:covered/1000, parallel_ms:parallel/1000, uncovered_ms:(end-origin-covered)/1000,
      peak, groups:rows, issues, segments};
  }
  function at(report, ms) {
    const list = report.segments;
    let low = 0, high = list.length;
    while (low < high) {
      const mid = (low+high) >> 1;
      if (list[mid].end_ms <= ms) low = mid+1;
      else high = mid;
    }
    return list[low]?.start_ms <= ms ? list[low] : null;
  }
  function intervals(report, group, exclusive=false) {
    const result = [];
    for (const s of report.segments) {
      if (!s.groups.includes(group) || (exclusive && s.groups.length > 1)) continue;
      const prev = result[result.length-1];
      if (prev && prev[1] === s.start_ms) prev[1] = s.end_ms;
      else result.push([s.start_ms,s.end_ms]);
    }
    return result;
  }
  return {groups, parse, analyze, at, intervals};
})();
if (typeof module !== "undefined") module.exports = Runspan;
