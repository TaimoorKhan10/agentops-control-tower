"use strict";
const $ = id => document.getElementById(id);
const colors = {Model:"#63dcec", Read:"#71b7ff", Search:"#b39aff", Shell:"#60e9bb", Edit:"#ffbd73", Agent:"#f18fbd", Other:"#9db1c4"};
const series = [
  ["Read",0,1.6],["Read",2.2,4.7],["Read",6.5,8.8],["Read",12,13.2],["Read",15.4,17.1],
  ["Read",24.1,27.8],["Read",30,31.6],["Read",37.5,40],["Read",43,44.1],
  ["Search",1.1,3.2],["Search",3.8,7.6],["Search",10,11.6],["Search",23,26.5],["Search",29.6,31.1],
  ["Shell",3.1,5.8],["Shell",10.5,18],["Shell",21.5,25.1],["Shell",32.2,39.6],["Shell",42.6,48],
  ["Edit",8.4,10.7],["Edit",13.6,16.7],["Edit",20,21.4],["Edit",28.1,30.2],["Edit",40,42.1],
  ["Agent",4.5,13.9],["Agent",22,28.7],["Agent",31.6,36.3]
].sort((a,b)=>a[1]-b[1]);
let serial = 0;
function sample(rows) {
  return Runspan.analyze(rows.map(([group,a,b]) => ({group,start:Math.round(a*1e6),end:Math.round(b*1e6)})));
}
const sessions = {
  flight:sample([["Model",0,.45],["Read",.5,2.1],["Search",.65,2.75],["Model",2.15,3.05],["Edit",3.2,3.5]]),
  parallel:sample(series),
  serial:sample(series.map(([name,a,b]) => {
    const start = serial;
    serial += b-a;
    return [name,start,serial];
  })),
  codex:sample([["Read",0,2],["Shell",1,6],["Search",2,5],["Read",3,4],["Edit",8,9],["Shell",9,12]]),
  claude:sample([["Read",0,4],["Search",0,2],["Edit",5,6],["Shell",6,10]])
};
let current = sessions.parallel, reference = null, refName = "", mode = "current";
let exclusive = false, fraction = .5, playing = false, frame, lanes = [], bars = {};
const metrics = [["Window","window_ms"],["Call coverage","covered_ms"],["Parallel time","parallel_ms"],["Peak calls","peak"]];
function fmt(ms) {
  if (!ms) return "0 s";
  const [div,unit] = ms < 1 ? [.001,"µs"] : ms < 1000 ? [1,"ms"] : ms < 120000 ? [1000,"s"] :
                     ms < 3600000 ? [60000,"min"] : [3600000,"h"];
  return Number((ms/div).toPrecision(4))+" "+unit;
}
const diff = (a,b,duration=true) => {
  const n = Math.round((a-b)*1000)/1000;
  return (n>0?"+":n<0?"−":"") + (duration ? fmt(Math.abs(n)) : Math.abs(n));
};
const dot = g => '<i style="background:'+colors[g]+'"></i>';
const title = () => $("session").selectedOptions[0].textContent;
function issues(r) {
  return Object.entries(r.issues).map(([k,n])=>n+" "+k.replaceAll("_"," ")).join(", ");
}
function render() {
  stop();
  $("error").hidden = true;
  const warnings = [issues(current),reference && issues(reference) && "Baseline: "+issues(reference)].filter(Boolean);
  if (warnings.length) warn("Partial data · "+warnings.join(" · ")+". Excluded records can affect the comparison.");
  $("badge").textContent = current === sessions.local ? "Local" : "Synthetic";
  $("info").textContent = current.calls + " calls  ·  "+fmt(current.summed_ms)+" summed";
  $("metrics").innerHTML = metrics.map(([label,k])=>
    '<div class="metric"><small>'+label+'</small><strong>'+(k==="peak"?current[k]:fmt(current[k]))+
    '</strong>'+(reference?'<em>'+diff(current[k],reference[k],k!=="peak")+'</em>':'')+'</div>').join("");
  $("baseline").hidden = !reference;
  if (reference) {
    $("baseline").innerHTML = '<span>Change from <b>'+refName+'</b> · '+fmt(reference.covered_ms)+
      ' covered</span><button class="bare" id="clear">Remove comparison</button>';
    $("clear").onclick = ()=>{reference=null;render()};
  }
  lanes = Runspan.groups.filter(g=>current.groups[g]);
  bars = Object.fromEntries(lanes.map(g=>[g,Runspan.intervals(current,g,exclusive)]));
  $("labels").innerHTML = "<div>In flight</div>"+lanes.map(g=>"<div>"+dot(g)+g+"</div>").join("");
  $("times").innerHTML = "<div>"+current.peak+" peak</div>"+lanes.map(g=>
    "<div>"+fmt(current.groups[g][exclusive?"exclusive_ms":"covered_ms"])+"</div>").join("");
  $("timeline").style.height = (104+39*lanes.length)+"px";
  $("note").hidden = !exclusive;
  $("note").textContent = "Highlighted intervals show when only that group was active. The top line counts all calls.";
  $("all").setAttribute("aria-pressed",String(!exclusive));
  $("exclusive").setAttribute("aria-pressed",String(exclusive));
  const ranked = [...lanes].sort((a,b)=>current.groups[b].exclusive_ms-current.groups[a].exclusive_ms);
  const top = ranked[0], amount = current.groups[top].exclusive_ms;
  $("insight").textContent = (amount?top+" ran alone for "+fmt(amount)+". ":"No group ran alone. ")+
    "Calls totaled "+fmt(current.summed_ms)+" across "+fmt(current.covered_ms)+" of coverage. "+
    fmt(current.uncovered_ms)+" had no recorded calls.";
  $("columns").innerHTML = ["Group","Calls","Sum","Covered","Exclusive",...(reference?["Δ covered"]:[])].map(t=>"<th>"+t+"</th>").join("");
  for (const g of Runspan.groups) if (reference?.groups[g] && !current.groups[g]) ranked.push(g);
  $("breakdown").innerHTML = ranked.map(g=>{
    const row = current.groups[g] || {calls:0, summed_ms:0,covered_ms:0,exclusive_ms:0};
    return "<tr><td>"+dot(g)+g+"</td><td>"+row.calls+"</td><td>"+fmt(row.summed_ms)+"</td><td>"+
      fmt(row.covered_ms)+"</td><td>"+fmt(row.exclusive_ms)+"</td>"+
      (reference?"<td>"+diff(row.covered_ms,reference.groups[g]?.covered_ms||0)+"</td>":"")+"</tr>";
  }).join("");
  $("play").disabled = !current.window_ms;
  $("cursor").disabled = !current.window_ms;
  paint();
  inspect(fraction);
}

function draw(ctx,width,height,exported=false) {
  const px = t => width*t/(current.window_ms||1);
  const level = n => 93-53*n/(current.peak||1);
  ctx.font = '13px monospace';
  const ticks = current.window_ms ? (width>640?8:width>360?4:2) : 0;
  for (let i=0;i<=ticks;i++) {
    const f = i/(ticks||1), x = Math.round(width*f);
    ctx.fillStyle="#293038";
    ctx.fillRect(Math.min(x,width-1),30,1,height-33);
    ctx.textAlign=i===0?"left":i===ticks?"right":"center";
    ctx.fillStyle="#a2acb8";
    ctx.fillText(fmt(current.window_ms*f),x,16);
  }
  const grad = ctx.createLinearGradient(0,33,0,96);
  grad.addColorStop(0,"#55e4b64d"); grad.addColorStop(1,"#55e4b608");
  ctx.beginPath(); ctx.moveTo(0,93);
  for (const s of current.segments) {
    const y = level(s.active);
    ctx.lineTo(px(s.start_ms),y); ctx.lineTo(px(s.end_ms),y);
  }
  ctx.lineTo(width,93);
  ctx.fillStyle=grad;ctx.fill();ctx.lineWidth=1.7;ctx.strokeStyle="#61ebbe";ctx.stroke();
  lanes.forEach((g,i)=>{
    const y=104+i*39+11;
    ctx.fillStyle="#ffffff09";ctx.fillRect(0,y,width,17);
    function strip(intervals,color) {
      ctx.fillStyle=color;
      for(const [a,b] of intervals){
        const x=px(a), w=Math.max(.65,px(b)-x);
        ctx.beginPath();ctx.roundRect(x,y,w,17,Math.min(3,w/2));ctx.fill();
      }
    }
    if (exclusive && !exported) strip(Runspan.intervals(current,g),colors[g]+"2b");
    strip(exported && exclusive?Runspan.intervals(current,g):bars[g],colors[g]);
  });
}
function paint(){
  const c = $("chart"), {clientWidth:w,clientHeight:h} = $("plot");
  const ratio=Math.min(devicePixelRatio||1,3);
  c.width=w*ratio;c.height=h*ratio;
  const ctx=c.getContext("2d");
  ctx.scale(ratio,ratio);
  draw(ctx,w,h);
}
function inspect(f){
  fraction = current.window_ms? Math.max(0,Math.min(1,f)):0;
  const ms = current.window_ms*fraction, span = Runspan.at(current,ms);
  $("cursor").value=Math.round(fraction*10000);
  $("marker").style.left=(fraction*100)+"%";
  const t=fmt(ms);
  $("marker").firstChild.textContent=t;
  $("stamp").textContent=t;
  const status = span?.active ? span.active+" in flight · "+span.groups.join(", ") :
                     fraction===1?"End of session":"No calls in flight";
  $("live").textContent=status;
  $("cursor").setAttribute("aria-valuetext",t+" · "+status);
}
function stop(){
  playing=false;cancelAnimationFrame(frame);
  $("play").classList.remove("running");
  $("play").title="Play timeline";$("play").setAttribute("aria-label","Play timeline");
}
$("play").onclick=()=>{
  if(playing) return stop();
  if(fraction>=1) inspect(0);
  playing=true;
  $("play").classList.add("running");
  $("play").title="Pause";$("play").setAttribute("aria-label","Pause timeline");
  const start=performance.now()-fraction*16000;
  function tick(t){
    inspect((t-start)/16000);
    if(fraction>=1) stop(); else frame=requestAnimationFrame(tick);
  }
  frame=requestAnimationFrame(tick);
};
$("cursor").oninput=e=>{stop();inspect(Number(e.target.value)/10000)};
$("cursor").onpointermove=e=>{
  if(playing || e.pointerType!=="mouse") return;
  const r=e.currentTarget.getBoundingClientRect();
  inspect((e.clientX-r.left)/r.width);
};
$("session").onchange=()=>{current=sessions[$("session").value];fraction=.5;render()};
$("exclusive").onclick=()=>{exclusive=true;render()};
$("all").onclick=()=>{exclusive=false;render()};
new ResizeObserver(paint).observe($("plot"));

function warn(text){ $("error").textContent=text;$("error").hidden=false; }
function choose(target){
  $("modal").close();mode=target;$("file").value="";$("file").click();
}
$("open").onclick=()=>choose("current");
$("file").onchange=()=>loadFile($("file").files[0],mode);
let revision=0;
async function loadFile(file,target){
  if (!file) return;
  const ticket=++revision;
  if (file.size>20*1024*1024) return warn("This file exceeds 20 MiB. Use the Python CLI for large sessions.");
  try {
    const text=await file.text();
    if (ticket!==revision) return;
    const report=Runspan.parse(text);
    if (target==="baseline"){reference=report;refName="Local baseline";}
    else {
      sessions.local=report;current=report;
      if (!$("session").querySelector('[value=local]')) $("session").add(new Option("Local session","local"));
      $("session").value="local";fraction=.5;
    }
    render();
  } catch (error) {
    warn(error.constructor===Error?error.message:"Unable to read this file. Choose a JSONL log or replayd flight.");
  }
}
window.ondragover=e=>{
  e.preventDefault();
  if(e.dataTransfer.types.includes("Files") && !$("modal").open) $("drop").hidden=false;
};
window.ondragleave=e=>{if(!e.relatedTarget)$("drop").hidden=true};
window.ondrop=e=>{
  e.preventDefault();$("drop").hidden=true;
  if($("modal").open) return;
  if(e.dataTransfer.files.length!==1) return warn("Drop one session at a time. Use Compare for a baseline.");
  loadFile(e.dataTransfer.files[0],"current");
};
function dialog(title,html){
  stop();$("title").textContent=title;$("body").innerHTML=html;$("modal").showModal();
}
document.querySelector(".close").onclick=()=>$("modal").close();
$("compare").onclick=()=>{
  dialog("Compare with a baseline",'<p>Changes show the current session minus the selected baseline. The timeline always shows the current session.</p>'+
    '<button class="row primary" id="chooseBase">Open baseline file</button>'+
    [...$("session").options].filter(o=>samplesOnly(o)).map(o=>
    '<button class="row" data-key="'+o.value+'">'+o.textContent+' · '+fmt(sessions[o.value].covered_ms)+' covered</button>').join(""));
  function samplesOnly(o){return o.value!=="local" && sessions[o.value]!==current}
  $("chooseBase").onclick=()=>choose("baseline");
  for(const btn of $("body").querySelectorAll("[data-key]")) btn.onclick=()=>{
    reference=sessions[btn.dataset.key];refName=btn.textContent.split(" · ")[0];
    $("modal").close();render();
  };
};
$("helpBtn").onclick=()=>dialog("Reading a session",`
  <p><b>Try the two review sessions.</b> Both contain the same synthetic calls. The sequential version puts every call back to back. Choose Compare to see the difference.</p>
  <p><b>Open a local file.</b> Choose a Codex or Claude Code JSONL log with paired IDs and timezone-aware timestamps, or one compact replayd flight file with relative timings. Model includes explicitly instrumented model calls only. Limit 20 MiB. Unknown events are ignored. Check the matched count against your source.</p>
  <p><b>Inspect the chart.</b> Drag the cursor, use the arrow keys or press play. Playback compresses a session into 16 seconds. The line shows outstanding calls. Each lane merges overlapping calls from the same group.</p>
  <p><b>Window</b> spans the first matched call to the last result. <b>Coverage</b> counts time with at least one call in flight. <b>Parallel time</b> counts two or more. <b>Exclusive</b> highlights periods when only one group is active.</p>
  <p>These are observed intervals, including possible queueing and logging delays. A gap alone cannot establish model latency or the benefit of removing a tool.</p>
  <p><b>Privacy.</b> This app reads logs in memory in your browser. Reports include relative timing, group labels and counts. Review them before sharing. Reload to clear the session.</p>
  <a href="https://github.com/TaimoorKhan10/agentops-control-tower/tree/master/runspan#input-and-privacy" target="_blank" rel="noopener">Supported log formats and CLI</a>`);
render();
function save(blob,name){
  const a=document.createElement("a");
  a.download=name;a.href=URL.createObjectURL(blob);a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function exportPNG() {
  const c=document.createElement("canvas");
  const h=104+39*lanes.length;
  c.width=2200;c.height=(h+265)*2;
  const ctx=c.getContext("2d");
  ctx.scale(2,2);ctx.fillStyle="#121519";ctx.fillRect(0,0,1100,h+265);
  function label(x,y,s,size=16,color="#b5c0ca",align="left"){
    ctx.fillStyle=color;ctx.font=size+"px Arial, sans-serif";ctx.textAlign=align;ctx.fillText(s,x,y);
  }
  label(36,49,"Runspan",28,"#60e9bb");
  label(1065,48,title()+"   /   "+$("badge").textContent+"   /   "+current.calls+" calls"+(issues(current)?"   /   Partial":""),17,"#e9edf0","right");
  metrics.forEach(([name,key],i)=>{
    label(36+265*i,101,name);
    label(36+265*i,141,key==="peak"?current[key]:fmt(current[key]),32,"#f0f3f5");
  });
  ctx.save();ctx.translate(144,180);draw(ctx,810,h,true);ctx.restore();
  label(36,256,"In flight");label(1065,256,current.peak+" peak",16,"#b5c0ca","right");
  lanes.forEach((g,i)=>{
    label(36,309+i*39,g,17,colors[g]);
    label(1065,309+i*39,fmt(current.groups[g].covered_ms),16,colors[g],"right");
  });
  label(36,h+229,"github.com/TaimoorKhan10/agentops-control-tower",16);
  label(1065,h+229,"Recorded tool activity",16,"#b5c0ca","right");
  c.toBlob(blob=>blob?save(blob,"runspan.png"):warn("Unable to save chart."),"image/png");
}
$("export").onclick=()=>{
  dialog("Export session",`<p>Exports include timing and group counts. They omit the filename, absolute timestamps, IDs, prompts, arguments and outputs. Review timing patterns before sharing.</p>
    <button class="row primary" id="png">Save full timeline · PNG</button>
    <button class="row" id="json">Save timing data · JSON</button>
    <p>Both exports contain the current session only.</p>
    <button class="row" id="copy">Copy summary</button>
    <div id="offline"></div>`);
  if(location.protocol!=="file:") $("offline").innerHTML='<a class="button row" href="runspan.zip" download>Download offline app · ZIP</a>';
  $("png").onclick=()=>{exportPNG();$("modal").close()};
  $("json").onclick=()=>{
    save(new Blob([JSON.stringify(current,null,2)+"\n"],{type:"application/json"}),"runspan.json");
    $("modal").close();
  };
  $("copy").onclick=async()=>{
    const message="Runspan · "+title()+" ("+$("badge").textContent.toLowerCase()+
      (issues(current)?", partial":"")+")\n"+current.calls+" calls · "+fmt(current.window_ms)+" window · "+
      fmt(current.covered_ms)+" covered · "+fmt(current.parallel_ms)+" parallel · "+current.peak+" peak"+
      (reference?"\nCoverage change from "+refName+(issues(reference)?" (partial)":"")+": "+
      diff(current.covered_ms,reference.covered_ms):"")+"\nhttps://github.com/TaimoorKhan10/agentops-control-tower/tree/master/runspan";
    try {await navigator.clipboard.writeText(message);$("copy").textContent="Copied";}
    catch { $("copy").textContent="Select the summary below";$("offline").textContent=message; }
  };
};
