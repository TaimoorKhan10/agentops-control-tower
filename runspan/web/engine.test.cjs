"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const {spawnSync} = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const {parse, analyze, intervals, at} = require("./engine.js");
const root = path.resolve(__dirname,"../..");
function fixture(name){
  return fs.readFileSync(path.join(root,"runspan/examples",name+".jsonl"),"utf-8");
}
function checkPython(data) {
  const result = spawnSync(process.env.PYTHON || "python", ["-S","-m","runspan","-","--json"],
    {cwd:root, input:data, encoding:"utf8", maxBuffer:12*1024*1024});
  assert.equal(result.status,0,result.stderr);
  assert.deepEqual(parse(data),JSON.parse(result.stdout));
}
for (const agent of ["codex","claude"]) test("Matches Python on "+agent, ()=>checkPython(fixture(agent)));
test("Malformed input, duplicate IDs, reversed lines and redaction",()=>{
  const data=fixture("codex").trim().split("\n");
  data.push(data[0],"not JSON","[]");
  const log = data.reverse().join("\n").replace("exec_command","private-identifier")
    .replaceAll("synthetic","private-result").replaceAll('"four"','"private-id"');
  const r=parse(log);
  assert.deepEqual(r.issues,{invalid_records:2,duplicate_ids:1});
  assert.equal(r.groups.Other.calls,1);
  assert.doesNotMatch(JSON.stringify(r),/private|2026-/);
  checkPython(log);
});
test("Reject missing pairs and invalid dates",()=>{
  assert.throws(()=>parse("no data"),/No complete/);
  assert.throws(()=>parse(fixture("codex").replaceAll("2026-01-01","2026-02-30")),/No complete/);
  checkPython(fixture("codex").replace("00:00:00Z","05:00:00.000051+05:00"));
});
test("Coalesces group intervals but retains the peak and half-open boundaries",()=>{
  const result=analyze([{group:"Read",start:0,end:4000},{group:"Read",start:2000,end:5000},
    {group:"Search",start:4000,end:6000}]);
  assert.equal(at(result,2).active,2);
  assert.deepEqual(at(result,5).groups,["Search"]);
  assert.equal(at(result,6),null);
  assert.deepEqual(intervals(result,"Read"),[[0,5]]);
  assert.deepEqual(intervals(result,"Read",true),[[0,4]]);
});
test("Python and browser agree across 1,000 interleaved call pairs",()=>{
  let state=315;
  function rnd(n){state=(Math.imul(state,1664525)+1013904223)>>>0;return state%n;}
  const rows=[];
  function emit(ms,payload){
    rows.push(JSON.stringify({timestamp:new Date(1700000000000+ms).toISOString(),type:"response_item",payload}));
  }
  for(let i=0;i<1000;i++){
    const start=rnd(100000), call_id=String(i);
    emit(start,{type:"function_call",call_id,name:["ls","edit","grep","bash","task","custom"][rnd(6)]});
    emit(start+rnd(300),{type:"function_call_output",call_id});
  }
  checkPython(rows.reverse().join("\n"));
});
test("Profile one replayd flight with model spans and no payloads",()=>{
  const tape=JSON.parse(fs.readFileSync(path.join(root,"runspan/examples/flight.json"),"utf8"));
  tape.calls[0].result="private-output";
  tape.calls[1].arguments={name:"private-input"};
  const text=JSON.stringify(tape);
  const r=parse(text);
  assert.equal(r.groups.Model.calls,2);
  assert.equal(r.groups.Model.exclusive_ms,750);
  assert.equal(r.parallel_ms,2050);
  assert.doesNotMatch(JSON.stringify(r),/private|draft|review/);
  checkPython(text);
  for(const bad of [text+"\n"+text,fixture("codex")+"\n"+text,text+"\n"+fixture("claude"),
    text.replace('"start_us":0','"start_us":-1'),text.replace('"duration_us":450000','"duration_us":false')]){
    assert.throws(()=>parse(bad),/flight/);
    const result=spawnSync(process.env.PYTHON||"python",["-S","-m","runspan","-","--json"],
      {cwd:root,input:bad,encoding:"utf8"});
    assert.equal(result.status,2);
    assert.doesNotMatch(result.stderr,/private/);
  }
});
