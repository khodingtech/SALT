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

function table(columns, rows) {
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
  el("data").replaceChildren(t);
}

function details(s) {
  el("pages").hidden = true;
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
  } else if (s.log.length) table(["Local time","Session activity"],s.log);
  else empty("Activity will appear when you start a run.");
}

function config() {
  const flow = el("file").value.endsWith(".flow.json");
  put("workerLabel", flow ? "Parallel steps" : "Workers");
  put("hint", !el("file").value ? "Add a .slt or .flow.json file to the selected folder." :
    flow ? "Flow · Run independent steps together" : "Concurrent · Up to 8 local workers");
  put("run", "▶　" + (state?.name === el("file").value && ["failed","stopped"].includes(state?.status)
    ? "Resume" : "Run") + (flow ? " workflow" : " workload"));
}

function render(s) {
  const changed = !state || state.status !== s.status || state.name !== s.name ||
    state.elapsed !== s.elapsed || state.rows[0]?.[1] !== s.rows[0]?.[1] ||
    state.rows[0]?.[0] !== s.rows[0]?.[0];
  state = s;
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
  put("connection","Local · Connected");
  el("connection").className = "online";
  put("disk",(s.free/2**30).toFixed(1)+" GB free on workload drive");
  put("db",s.database);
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
  action("/run",{name:el("file").value, workers:+el("workers").value, batch:+el("batch").value});
};
el("stop").onclick = () => action("/stop",{});
for (const button of document.querySelectorAll("nav button")) button.onclick = () => {
  tab = button.dataset.view;
  for (const b of document.querySelectorAll("nav button")) b.setAttribute("aria-pressed",String(b===button));
  if (state) details(state);
};
el("prev").onclick = () => {offset=Math.max(0,offset-20);revision++;refresh();};
el("next").onclick = () => {offset+=20;revision++;refresh();};
refresh();
setInterval(()=>{if (!document.hidden) refresh();}, 1200);
