"use strict";
const el = id => document.getElementById(id);
const put = (id, value) => { el(id).textContent = value; };
const token = location.hash.slice(1) || sessionStorage.getItem("salt");
if (token) sessionStorage.setItem("salt", token);
history.replaceState(null, "", "/");
let tab = "results", offset = 0, state, lastFiles, loading = false, revision = 0;

async function api(path, body) {
  const response = await fetch(path, {method:"POST", headers:{
    "Content-Type":"application/json", "Authorization":"Bearer " + token
  }, body:JSON.stringify(body)});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed");
  return result;
}

function warning(message) {
  put("alert", message);
  el("alert").hidden = !message;
}

function empty(message) {
  const box = document.createElement("div");
  box.className = "empty";
  box.innerHTML = '<svg width="36" height="36" viewBox="0 0 36 36" aria-hidden="true"><rect x="4" y="5" width="28" height="26" rx="5"/><path d="M4 13h28M11 20h14M11 25h9"/></svg>';
  box.append(message);
  el("data").replaceChildren(box);
}

function table(columns, rows, target="data") {
  const t = document.createElement("table");
  const head = t.createTHead().insertRow();
  for (const title of columns) {
    const th = document.createElement("th");
    th.textContent = title;
    head.append(th);
  }
  const body = t.createTBody();
  for (const cells of rows) {
    const row = body.insertRow();
    for (const value of cells) row.insertCell().textContent = value;
  }
  el(target).replaceChildren(t);
  return body;
}

function details(s) {
  el("pages").hidden = true;
  el("history").hidden = tab !== "history";
  el("backups").hidden = tab !== "backups";
  el("data").hidden = ["history","backups"].includes(tab);
  if (el("data").hidden) return;
  if (tab === "results") {
    if (!s.count) return empty(s.status === "completed" ? "No output items." : "Results appear here after a run completes.");
    table(["Output", "Index", "Value"], s.rows);
    el("pages").hidden = s.count <= 20;
    put("range", (offset+1) + "–" + (offset+s.rows.length) + " of " + s.count);
    el("prev").disabled = !offset;
    el("next").disabled = offset+20 >= s.count;
  } else if (tab === "workers") {
    if (s.stats?.length) {
      table(["Report", "Processed", "Stale", "Renewals"], s.stats.map((w,i) =>
        [i+1,w.processed,w.stale,w.heartbeat_renewals]));
    } else if (s.claims?.length) table(["Claim owner", "Tasks"], s.claims);
    else empty(s.kind === "flow" ? "Flow uses threads. See Workflow for step progress." : "No worker claims to display.");
  } else if (tab === "flow") {
    if (!s.waves) return empty("Run a workflow to inspect its execution order.");
    table(["Wave", "Step", "State", "New items"], s.waves.flatMap((wave,i) => wave.map(n =>
      [i+1,n,s.finished?.includes(n) ? "Completed" : s.active?.includes(n) ? "Active wave" : "Waiting",s.steps?.[n]?.newly_processed ?? "—"])));
    diagram(s);
  } else if (s.log.length) table(["Local time","Session activity"],s.log);
  else empty("Activity will appear when you start a run.");
}

function config() {
  const flow = el("file").value.endsWith(".flow.json");
  put("workerLabel", flow ? "Parallel steps" : "Workers");
  put("hint", !el("file").value ? "Add a .slt or .flow.json file to the selected folder." :
    flow ? "Flow · Run independent steps together" : "Concurrent · Up to 8 local workers");
  put("run", "▶　" + (!state?.benchmark && state?.name === el("file").value && ["failed","stopped"].includes(state?.status)
    ? "Resume" : "Run") + (flow ? " workflow" : " workload"));
}

function render(s) {
  for (const id of ["cpu","ram"]) {
    const value = s.resources[id];
    el(id).hidden = value == null;
    if (value != null) el(id).value = value;
    put(id+"Value", value == null ? "—" : value+"%");
  }
  const changed = !state || state.status !== s.status || state.name !== s.name ||
    state.elapsed !== s.elapsed || state.rows[0]?.[1] !== s.rows[0]?.[1] ||
    state.rows[0]?.[0] !== s.rows[0]?.[0];
  const refreshHistory = state?.status !== s.status || state?.attempt !== s.attempt;
  state = s;
  if (refreshHistory && tab === "history") loadHistory();
  const files = JSON.stringify(s.library);
  if (files !== lastFiles) {
    const previous = el("file").value;
    el("file").replaceChildren(...s.library.map(n => new Option(n,n)));
    el("file").value = s.library.includes(previous) ? previous :
      s.library.find(n => n.endsWith(".slt")) || s.library[0] || "";
    lastFiles = files;
  }
  config();
  const busy = ["running","stopping"].includes(s.status);
  for (const id of ["file","batch","workers","run"]) el(id).disabled = busy || !s.library.length;
  el("stop").hidden = !busy;
  el("stop").disabled = s.status === "stopping";
  el("bench").disabled = el("run").disabled;
  el("edit").disabled = !s.library.length;
  el("backup").disabled = busy;
  put("connection","Local · Connected");
  el("connection").className = "online";
  put("disk",(s.free/2**30).toFixed(1)+" GB free on workload drive");
  put("db",s.benchmark ? "Temporary" : s.database);
  put("status",s.status);
  put("name",s.name || "Ready to run");
  put("elapsed",s.elapsed == null ? "—" : s.elapsed.toFixed(2)+" s");
  const flow = s.kind === "flow";
  const total = flow ? s.waves.flat().length : s.total;
  const done = flow ? s.finished?.length || 0 : s.status === "completed" ? total : s.done;
  const pct = s.status === "completed" ? 100 : total && done != null ? Math.floor(done*100/total) : null;
  el("arc").setAttribute("stroke-dasharray",(pct ?? 0)+" 100");
  put("percent",pct == null ? "—" : pct+"%");
  put("summary",total == null ? (busy ? "Validating input…" : "Choose a workload to begin.") :
    (done ?? "—")+" of "+total+(flow ? " steps" : " tasks")+" complete");
  put("metric",flow ? "Parallel limit" : "Claimed tasks");
  put("claims",flow ? s.workers : s.claims?.reduce((a,c)=>a+c[1],0) ?? "—");
  put("note",s.status === "failed" ? "Run failed · "+s.error :
    s.status === "stopped" ? "Stopped · Resume after active leases expire" :
    s.refresh_pending ? "Waiting for a database snapshot…" :
    s.new != null ? s.new+" new · "+s.replays+" total replay attempts" :
    s.count ? s.count+" output items" : "Local execution · SQLite checkpoints");
  if (s.benchmark) {
    put("metric","Benchmark trial");
    put("claims",(s.trial || 0)+" of 3");
    if (s.status === "completed") put("note","Median "+s.median_ms+" ms · Three fresh runs");
    else if (busy) put("note","Benchmark · Isolated temporary databases");
  }
  if (s.history_error) put("note","Could not save history. Check local storage.");
  if (changed || busy) details(s);
}

async function refresh() {
  if (loading) return;
  loading = true;
  const requested = revision;
  try {
    const data = await api("/view",{offset});
    if (requested === revision) {
      if (offset && offset >= data.count) {offset=0; revision++;}
      else render(data);
    }
  } catch (e) {
    put("connection","Disconnected");
    el("connection").className = "";
    el("run").disabled = true;
    warning(e.message);
  } finally {
    loading = false;
    if (requested !== revision) refresh();
  }
}
async function action(path, data) {
  warning("");
  try {
    await api(path,data);
    offset = 0;
    revision++;
    refresh();
  } catch(e) {warning(e.message);}
}
el("file").onchange = config;
el("launcher").onsubmit = event => {
  event.preventDefault();
  choose("results");
  action("/run",options());
};
el("stop").onclick = () => action("/stop",{});
for (const button of document.querySelectorAll("nav button")) button.onclick = () => {
  tab = button.dataset.view;
  for (const b of document.querySelectorAll("nav button")) b.setAttribute("aria-pressed",String(b===button));
  if (state) details(state);
  if (tab === "history") loadHistory();
  if (tab === "backups") loadBackups();
};
el("prev").onclick = () => {offset=Math.max(0,offset-20);revision++;refresh();};
el("next").onclick = () => {offset+=20;revision++;refresh();};
refresh();
setInterval(()=>{if (!document.hidden) refresh();}, 1200);

function options() {
  return {name:el("file").value,workers:+el("workers").value,batch:+el("batch").value};
}
function choose(view) {
  document.querySelector('[data-view="'+view+'"]').click();
}

async function editor(copy) {
  warning("");
  const name = el("file").value;
  try {
    const content = copy ? (await api("/edit",{name})).text :
      JSON.stringify({version:1,operation:"uppercase",items:["Acornhoek","SALT"]},null,2);
    el("filename").value = copy ? name.replace(/(\.flow\.json|\.slt)$/,"-copy$1") : "";
    el("source").value = content;
    put("issue","");
    el("editor").showModal();
  } catch(e) {warning(e.message);}
}
el("create").onclick = () => editor(false);
el("edit").onclick = () => editor(true);
el("close").onclick = () => el("editor").close();
el("save").onsubmit = async event => {
  event.preventDefault();
  const name = el("filename").value.trim();
  try {
    await api("/save",{name,text:el("source").value});
    el("editor").close();
    revision++;
    const view = await api("/view",{offset});
    render(view);
    el("file").value = name;
    config();
    choose("results");
  } catch(e) {put("issue",e.message);}
};

let trial;
el("bench").onclick = () => {
  if (!el("launcher").reportValidity()) return;
  trial = options();
  put("trialInfo",trial.name+" · Parallelism "+trial.workers+" · Batch size "+trial.batch);
  el("confirm").showModal();
};
el("dismiss").onclick = () => el("confirm").close();
el("measure").onsubmit = event => {
  event.preventDefault();
  el("confirm").close();
  choose("results");
  action("/benchmark",trial);
};

async function loadHistory() {
  try {
    const entries = await api("/history",{});
    const filter = el("filter").value;
    const rows = entries.filter(r => !filter || !!r.benchmark === (filter === "benchmarks"));
    charts(rows);
    if (!rows.length) return put("records","No matching attempts recorded.");
    const body = table(["Finished","File","Status","Workers × batch","Outputs","Time","Trial times","Recovery"],rows.map(r=>[
      new Date(r.time).toLocaleString(),r.name,r.error || r.status,
      r.workers+" × "+r.batch,r.count,r.median_ms != null ? r.median_ms+" ms median" : r.elapsed.toFixed(2)+" s",
      r.samples?.join(" / ") || "—",""]),"records");
    rows.forEach((r,i) => {
      if (!r.attempt || !r.digest || !(r.job_id || r.flow_id) || r.benchmark ||
          !["failed","stopped"].includes(r.status)) return;
      const button = document.createElement("button");
      button.textContent = "Retry unfinished";
      button.disabled = ["running","stopping"].includes(state?.status);
      button.onclick = () => action("/retry",{attempt:r.attempt});
      body.rows[i].lastChild.append(button);
    });
  } catch(e) {warning(e.message);}
}
el("filter").onchange = loadHistory;

async function loadBackups() {
  try {
    const names = await api("/backups",{});
    if (!names.length) return put("copies","No snapshots yet.");
    const body = table(["Snapshot · UTC","Recovery"],names.map(n=>[n,""]),"copies");
    names.forEach((name,i)=>{
      const button = document.createElement("button");
      button.textContent = "Restore copy";
      button.onclick = () => snapshot(name);
      body.rows[i].cells[1].append(button);
    });
  } catch(e) {warning(e.message);}
}

async function snapshot(name) {
  warning("");
  put("message","Verifying database…");
  try {
    const result = await api(name ? "/restore" : "/backup",name ? {name} : {});
    put("message",name ? "Restored beside the active database as "+result.name :
      "Saved in "+state.database+".backups / "+result.name);
    await loadBackups();
  } catch(e) {put("message",e.message);}
}
el("backup").onclick = () => snapshot();

function theme(dark) {
  document.documentElement.classList.toggle("dark",dark);
  put("theme",dark ? "Light mode" : "Dark mode");
}
theme(matchMedia("(prefers-color-scheme: dark)").matches);
try {
  const saved = localStorage.getItem("studio-theme");
  if (saved) theme(saved === "dark");
} catch {}
el("theme").onclick = () => {
  const dark = !document.documentElement.classList.contains("dark");
  theme(dark);
  try {localStorage.setItem("studio-theme",dark ? "dark" : "light");} catch {}
};

function svg(tag, attributes, label) {
  const node = document.createElementNS("http://www.w3.org/2000/svg",tag);
  for (const [key,value] of Object.entries(attributes)) node.setAttribute(key,value);
  if (label != null) node.textContent = label;
  return node;
}

function diagram(s) {
  const height = 24 + 58*Math.max(...s.waves.map(w=>w.length));
  const graph = svg("svg",{class:"graph",width:210*s.waves.length,height,
    role:"img","aria-label":"Workflow dependencies from left to right"});
  const nodes = new Map();
  s.waves.forEach((wave,i)=>wave.forEach((name,j)=>{
    nodes.set(name,[105+210*i,height/2+58*(j-(wave.length-1)/2)]);
  }));
  for (const [name,[x,y]] of nodes) {
    for (const parent of s.dependencies[name]) {
      const [a,b] = nodes.get(parent);
      graph.append(svg("path",{d:`M${a+80} ${b} C${a+105} ${b} ${x-105} ${y} ${x-82} ${y} m-6 -4 l6 4 -6 4`}));
    }
  }
  for (const [name,[x,y]] of nodes) {
    const status = s.finished?.includes(name) ? "done" : s.active?.includes(name) ? "active" : "waiting";
    const group = svg("g",{class:status});
    group.append(svg("title",{},name+" · "+status),
      svg("rect",{x:x-80,y:y-19,rx:9,width:160,height:38}),
      svg("text",{x,y:y+5},name.length>17 ? name.slice(0,16)+"…" : name));
    graph.append(group);
  }
  el("data").prepend(graph);
}

function charts(rows) {
  const target = el("charts");
  target.replaceChildren();
  for (const benchmark of [false,true]) {
    const series = rows.filter(r=>r.status==="completed" && !!r.benchmark===benchmark)
      .slice(0,20).reverse();
    if (!series.length) continue;
    const values = series.map(r=>benchmark ? r.median_ms : r.elapsed*1000);
    const peak = Math.max(...values);
    const chart = document.createElement("div");
    const title = document.createElement("p");
    title.textContent = (benchmark ? "Benchmark median" : "Run duration")+
      " · latest "+values.at(-1).toFixed(2)+" ms · peak "+peak.toFixed(2)+" ms";
    const bars = svg("svg",{viewBox:"0 0 500 80",role:"img",
      "aria-label":title.textContent+", oldest to newest"});
    values.forEach((value,i)=>{
      const height = 76*value/(peak || 1);
      const bar = svg("rect",{x:5+25*i,y:80-height,width:18,height,rx:3});
      bar.append(svg("title",{},series[i].name+" · "+new Date(series[i].time).toLocaleString()+
        " · "+value.toFixed(3)+" ms"));
      bars.append(bar);
    });
    chart.append(title,bars);
    target.append(chart);
  }
}

let projection, report, importRevision = 0;
function reportPage(start) {
  const {columns,records} = report;
  const end = Math.min(start + 10, records.length);
  table(columns,records.slice(start,end),"sample");
  el("sample").scrollTop = 0;
  put("reportRange",records.length ? (start+1)+"–"+end+" of "+records.length : "No rows");
  el("reportPrev").disabled = start === 0;
  el("reportNext").disabled = end === records.length;
  el("reportPrev").onclick = () => reportPage(start-10);
  el("reportNext").onclick = () => reportPage(end);
}
async function downloadReport(output) {
  const current = report;
  if (!current) return;
  try {
    const {source} = await api("/project",{...current.request,output});
    if (report !== current) return;
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([source],{type:output==="csv" ? "text/csv" : "application/json"}));
    link.download = "salt-"+current.request.operation+"."+output;
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),10000);
  } catch(e) {if (report === current) put("selection",e.message);}
}
el("csvReport").onclick = () => downloadReport("csv");
el("jsonReport").onclick = () => downloadReport("json");

function clearProjection() {
  projection = report = null;
  el("reportActions").hidden = true;
  el("review").hidden = false;
  el("groupControl").hidden = true;
  el("review").disabled = true;
  el("sample").replaceChildren();
  put("selection","");
  return ++importRevision;
}
el("importData").onclick = () => {
  el("projection").reset();
  for (const id of ["column","where","groupBy"]) el(id).replaceChildren();
  el("equals").disabled = true;
  clearProjection();
  el("importer").showModal();
};
el("cancelImport").onclick = () => el("importer").close();
el("importer").onclose = clearProjection;

async function previewImport(reset) {
  const revision = clearProjection();
  const file = el("dataset").files[0];
  if (reset) {
    for (const id of ["column","where","groupBy"]) el(id).replaceChildren();
    el("equals").value = "";
    el("operation").value = "uppercase";
  }
  const operation = el("operation").value;
  const grouped = ["summary","count"].includes(operation);
  el("groupControl").hidden = !grouped;
  el("review").hidden = !["uppercase","sha256"].includes(operation);
  const where = el("where").value;
  el("equals").disabled = !where;
  if (!file) return;
  if (file.size > 262144) return put("selection","Use salt-data for files over 256 KiB.");
  put("selection","Reading dataset…");
  try {
    const content = await new Promise((resolve,reject)=>{
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.onerror = () => reject(new Error("Could not read this file."));
      reader.readAsDataURL(file);
    });
    if (revision !== importRevision) return;
    const request = {kind:file.name.split(".").pop().toLowerCase(),
      content, operation, group_by:grouped ? el("groupBy").value || null : null, column:el("column").value || null,
      where:where || null, equals:where ? el("equals").value : null};
    const result = await api("/project",request);
    if (revision !== importRevision) return;
    if (!el("column").options.length) {
      el("column").replaceChildren(...result.fields.map(n=>new Option(n,n)));
      el("groupBy").replaceChildren(new Option("All selected rows",""),...result.fields.map(n=>new Option(n,n)));
      el("where").replaceChildren(new Option("All rows",""),...result.fields.map(n=>new Option(n,n)));
    }
    if (result.records) {
      report = {...result,request};
      put("selection",result.selected+" of "+result.rows+" rows selected · Download includes all report rows");
      el("reportActions").hidden = false;
      reportPage(0);
      return;
    }
    put("selection",result.selected+" of "+result.rows+" rows selected · First 10 inputs");
    const items = JSON.parse(result.source).items;
    table(["#","Input"],items.slice(0,10).map((item,i)=>[i+1,item]),"sample");
    projection = result.source;
    el("review").disabled = !items.length;
  } catch(e) {
    if (revision === importRevision) put("selection",e.message);
  }
}
el("dataset").onchange = () => previewImport(true);
for (const id of ["column","operation","groupBy","where","equals"]) {
  el(id).oninput = () => previewImport(false);
}
el("projection").onsubmit = event => {
  event.preventDefault();
  if (!projection) return;
  el("filename").value = "imported.slt";
  el("source").value = projection;
  put("issue","");
  el("importer").close();
  el("editor").showModal();
};
