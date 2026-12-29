"use strict";
const $ = id => document.getElementById(id);
const token = location.hash.slice(1) || sessionStorage.getItem("salt");
if (token) sessionStorage.setItem("salt", token);
history.replaceState(null, "", "/builder");
const clone = structuredClone;
const pretty = value => JSON.stringify(value, null, 2);
let config, plan, inputs, selected = -1, tab = "inputs", report, currentFile, dirty = false, drag;
const past = [];
const groups = {
  data: ["Data & analysis", "M4 5a8 3 0 1 0 16 0a8 3 0 1 0 -16 0M4 5v14a8 3 0 0 0 16 0V5M4 12a8 3 0 0 0 16 0"],
  ai: ["AI & retrieval", "M10 3Q10 12 2 12Q10 12 10 21Q10 12 18 12Q10 12 10 3ZM19 2v6M16 5h6"],
  storage: ["State & cache", "M3 6h18v12H3zM3 12h18M7 9h2M7 15h2"],
  events: ["Events & monitoring", "M2 12h5l4-9 3 18 3-9h5"]
};
function node(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function btn(text, fn, cls) {
  const b = node("button", text, cls);
  b.onclick = fn;
  return b;
}
function group(method) {
  if (method === "compute.summarize") return "data";
  return {data:"data", sales:"data", rag:"ai", compute:"ai", cache:"storage", state:"storage",
          events:"events", monitor:"events"}[method.split(".")[0]];
}
function icon(method) {
  const key = group(method);
  const n = node("span", undefined, "icon "+key);
  n.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+groups[key][1]+'"/></svg>';
  return n;
}
async function api(action, params={}, path="/pipeline") {
  const response = await fetch(path, {method:"POST",headers:{"Content-Type":"application/json",
    Authorization:"Bearer "+token},body:JSON.stringify({action,...params})});
  const data = await response.json();
  if (!response.ok) throw Error(data.error || "Cannot reach Studio.");
  return data;
}
function note(message, state="") {
  $("notice").textContent = message;
  $("notice").className = state;
}
function remember() {
  past.push(clone({plan,inputs,selected}));
  while (past.length > 15) past.shift();
  $("undo").disabled = false;
}
function changed() {
  dirty = true;
  if (report && tab==="result") {
    const banner=$("panel").querySelector(".banner");
    if (banner) banner.textContent="Previous test · Run again to update.";
  }
  report = null;
  note("Edited · Check the steps before testing.");
  route();
}
function edit(fn) {
  remember(); fn(); changed(); inspect();
}
$("undo").onclick = () => {
  if (!past.length) return;
  ({plan,inputs,selected} = past.pop());
  $("undo").disabled = !past.length;
  tab = selected < 0 ? "inputs" : "step";
  changed(); inspect();
};
function openTab(name, index=selected, focus=false) {
  tab = name;
  selected = index;
  route(); inspect();
  if (focus && matchMedia("(max-width:720px)").matches) $("inspector").scrollIntoView();
}
function setPlan(data, id) {
  plan = clone(data.plan); inputs = clone(data.inputs);
  currentFile = id; report = null; dirty = false; past.length = 0;
  $("undo").disabled = true;
  options(); openTab("inputs",-1);
  note("Test mode · Each run starts with empty temporary storage.");
}
function options() {
  const menu = $("workflow");
  menu.replaceChildren(new Option("Branch sales","business"),new Option("Machine alerts","machine"),
                       new Option("Document search","documents"),new Option("Blank workflow","blank"));
  if (currentFile === "import") menu.add(new Option("Imported workflow","import"));
  for (const file of config.files) menu.add(new Option(file+" · saved","file:"+file));
  menu.value = currentFile;
}
function replaceOK() {
  return !dirty || confirm("Replace the current edits? Export any inputs you want to keep first.");
}
$("workflow").onchange = async () => {
  const key = $("workflow").value;
  $("workflow").value = currentFile;
  if (!replaceOK()) return;
  if (key.startsWith("file:")) {
    const keep = confirm("Saved copies contain steps only. Keep the inputs currently on screen? Cancel to use empty inputs.");
    $("app").inert = true;
    try {
      const data = await api("load",{name:key.slice(5)});
      setPlan({...data,inputs:keep ? inputs : {}},key);
    } catch (e) { note(e.message,"bad"); }
    finally { $("app").inert = false; }
  } else if (key === "blank") setPlan({plan:{version:1,steps:[],output:""},inputs:{}},key);
  else if (key !== "import") setPlan(config.templates[key],key);
};
function dragSource(button, info) {
  button.draggable = true;
  button.ondragstart = e => {
    drag = info; e.dataTransfer.setData("text/plain","SALT step");
    e.dataTransfer.effectAllowed = info.method ? "copy" : "move";
  };
  button.ondragend = () => { drag = null; };
}
function dropTarget(n,index) {
  n.ondragover = e => {
    if (!drag) return;
    e.preventDefault(); n.classList.add("over");
    e.dataTransfer.dropEffect = drag.method ? "copy" : "move";
  };
  n.ondragleave = () => n.classList.remove("over");
  n.ondrop = e => {
    e.preventDefault(); n.classList.remove("over");
    if (!drag) return;
    const {method,from} = drag; drag = null;
    if (method) add(method,index);
    else move(from,index > from ? index-1 : index);
  };
}
function add(method, index) {
  if (plan.steps.length >= 20) return note("The limit is 20 steps.","bad");
  let id = ({"data.import_records":"load","data.import_csv":"load","compute.summarize":"report",
    "rag.embed":"vector","state.put":"save","monitor.snapshot":"health"})[method] || method.split(".")[1], n = 2;
  const base = id;
  while (plan.steps.some(s=>s.id===id)) id = base+"_"+n++;
  edit(()=>{
    plan.steps.splice(index,0,{id,method,params:clone(config.methods[method].params)});
    if (!plan.output) plan.output = id;
    tab = "step"; selected = index;
  });
  $("steps").querySelector(".active")?.scrollIntoView({block:"nearest"});
}
function move(from,to) {
  if (from===to || to<0 || to>=plan.steps.length) return;
  edit(()=>{
    plan.steps.splice(to,0,...plan.steps.splice(from,1));
    selected = to; tab = "step";
  });
}
function library() {
  const box = $("tools"), search = $("search").value.toLowerCase().trim();
  box.replaceChildren();
  let count = 0;
  for (const [key,[title]] of Object.entries(groups)) {
    const methods = Object.entries(config.methods).filter(([m,s])=>group(m)===key &&
      (m+" "+s.title+" "+s.help).toLowerCase().includes(search));
    if (!methods.length) continue;
    box.append(node("h3",title));
    for (const [m,s] of methods) {
      const b = btn(undefined,()=>add(m,plan.steps.length),"item");
      b.append(icon(m),node("span",s.title)); b.title = s.help;
      dragSource(b,{method:m}); box.append(b); count++;
    }
  }
  $("count").textContent = count;
  if (!count) box.append(node("p","No matching steps. Try “sales” or “cache”."));
}
$("search").oninput = library;
function route() {
  $("size").textContent = plan.steps.length+" / 20 steps";
  $("start").className = tab==="inputs" ? "active" : "";
  const box = $("steps");
  box.replaceChildren();
  function gap(i) {
    const g = node("div",undefined,"drop");
    dropTarget(g,i); box.append(g);
  }
  plan.steps.forEach((s,i)=>{
    gap(i);
    const b = btn(undefined,()=>openTab("step",i,true),"card"+(selected===i && tab==="step"?" active":""));
    const meta = node("span",undefined,"meta");
    meta.append(node("strong",config.methods[s.method].title),node("small",s.id+" · "+s.method));
    b.append(node("span",String(i+1).padStart(2,"0"),"idx"),icon(s.method),meta);
    const trace = report?.steps[i];
    if (trace) b.append(node("span",trace.status,"pill "+trace.status));
    else if (s.when || s.require) b.append(node("span",s.when?"If":"Guard","pill"));
    dragSource(b,{from:i}); dropTarget(b,i); box.append(b);
  });
  gap(plan.steps.length);
  $("end").textContent = "Output · "+(plan.output || "Choose a step");
  $("check").disabled = $("test").disabled = $("save").disabled = !plan.steps.length;
}
$("start").onclick = ()=>openTab("inputs",-1,true);
$("end").onclick = ()=>openTab("result",selected,true);
for (const t of ["inputs","step","result"]) $(t+"Tab").onclick = ()=>openTab(t, selected<0 && t==="step"?0:selected);

function field(title,obj,key,type="text") {
  const label = node("label",title), input = node("input");
  input.type = type; input.value = obj[key]; input.autocomplete = "off";
  if (type==="number") input.step = "any";
  input.addEventListener("input",remember,{once:true});
  input.oninput = ()=>{
    obj[key] = type==="number" ? (input.value==="" ? null : Number(input.value)) : input.value;
    changed();
  };
  label.append(input); return label;
}
function rawEditor(title, value, apply) {
  const area = node("textarea"); area.value = pretty(value); area.rows = 11;
  area.spellcheck = false; area.setAttribute("aria-label", title);
  const warn = node("p");
  const b = btn("Apply JSON",()=>{
    try {
      const data = JSON.parse(area.value);
      if (!data || data.constructor !== Object) throw Error("Expected an object.");
      apply(data);
    } catch(e) { warn.textContent = e.message; }
  },"primary");
  showDialog(title,area,b,warn);
}
function inputPanel(panel) {
  panel.append(node("h2","Test inputs"),node("p","Change the sample values, then run the workflow. Inputs stay separate from your saved steps."));
  for (const [key,v] of Object.entries(inputs)) {
    if (key==="passage" && typeof v==="string") {
      const label=node("label","Document text"), area=node("textarea");
      area.rows=6;area.value=v;
      area.addEventListener("input",remember,{once:true});
      area.oninput=()=>{inputs[key]=area.value;changed();};
      label.append(area);panel.append(label);
    } else if (typeof v==="boolean") {
      const label = node("label",key==="fault"?"Device fault":key);
      const select = node("select"); select.add(new Option("Yes","true")); select.add(new Option("No","false"));
      select.value = String(v);
      select.onchange = ()=>edit(()=>{inputs[key]=select.value==="true";});
      label.append(select); panel.append(label);
    } else if (["string","number"].includes(typeof v)) {
      panel.append(field(key==="question"?"Question":key,inputs,key,typeof v==="number"?"number":"text"));
    }
  }
  if (Array.isArray(inputs.records) && inputs.records.length<=50 &&
      inputs.records.every(r=>r && typeof r.branch==="string" && typeof r.id==="string" &&
      typeof r.sales==="string" && (typeof r.units==="number" || r.units===null))) {
    panel.append(node("h3","Orders"));
    const labels = node("div",undefined,"order");
    for (const col of ["Branch","Sales (R)","Units",""]) labels.append(node("span",col));
    panel.append(labels);
    inputs.records.forEach((r,i)=>{
      const row = node("div",undefined,"order");
      for (const key of ["branch","sales","units"]) {
        const input = field("",r,key,key==="units"?"number":"text").lastChild;
        input.setAttribute("aria-label",key+" for order "+r.id);
        row.append(input);
      }
      const remove = btn("×",()=>edit(()=>inputs.records.splice(i,1)));
      remove.setAttribute("aria-label","Remove order "+r.id);
      row.append(remove); panel.append(row);
    });
    if (inputs.records.length<50) panel.append(btn("+ Add order",()=>edit(()=>{
      let n=1;
      while (inputs.records.some(r=>r.id===String(n).padStart(3,"0"))) n++;
      inputs.records.push({id:String(n).padStart(3,"0"),branch:"New branch",sales:"0.00",units:1});
    })));
    panel.append(node("h3","Try another question"));
    for (const q of ["Which branch sold the most?","How much did we sell in Acornhoek?","How many orders per branch?","Total sales by branch","Average units","How many rows?"]) {
      const row = node("div",undefined,"row");
      row.append(btn(q,()=>edit(()=>{inputs.question=q;}))); panel.append(row);
    }
  }
  panel.append(node("h3","Advanced inputs"),btn("Edit input JSON",()=>rawEditor("Edit input JSON",inputs,d=>{
    $("dialog").close(); edit(()=>{inputs=d;});
  })));
}
function stepPanel(panel) {
  const s = plan.steps[selected];
  if (!s) {panel.append(node("p","Choose a step in the sequence to adjust it.")); return;}
  const spec = config.methods[s.method];
  panel.append(node("h2",spec.title),node("p",spec.help),node("code",s.method));
  const controls = node("div",undefined,"row");
  const up = btn("↑ Up",()=>move(selected,selected-1)), down = btn("↓ Down",()=>move(selected,selected+1));
  up.disabled = !selected; down.disabled = selected===plan.steps.length-1;
  controls.append(up,down,btn("Remove",()=>edit(()=>{
    plan.steps.splice(selected,1);
    if (plan.output.split(".")[0]===s.id) plan.output=plan.steps.at(-1)?.id || "";
    selected = Math.min(selected,plan.steps.length-1);
  }),"danger"));
  panel.append(controls);
  const trace = report?.steps[selected];
  if (trace) {
    panel.append(node("h3","Last test · "+trace.status+(trace.elapsed_ms==null?"":" · "+trace.elapsed_ms+" ms")));
    if (trace.preview) panel.append(node("pre",trace.preview+(trace.truncated?"\n… Preview shortened":"")));
  }
  panel.append(node("h3","Settings"));
  for (const [key,v] of Object.entries(s.params||{})) {
    if (typeof v==="string" || typeof v==="number") panel.append(field(key,s.params,key,typeof v==="number"?"number":"text"));
    else if (typeof v==="boolean") {
      const label = node("label",key==="atomic"?"Reject the whole import if a row fails":key), select=node("select");
      select.add(new Option("Yes","true")); select.add(new Option("No","false")); select.value=String(v);
      select.onchange=()=>edit(()=>{s.params[key]=select.value==="true";});
      label.append(select); panel.append(label);
    } else if (v?.$ref) panel.append(field(key+" · from",v,"$ref"));
    else panel.append(node("label",key),node("pre",pretty(v)));
  }
  for (const key of ["when","require"]) if (s[key]) {
    panel.append(node("h3",key==="when"?"Run only when":"Stop unless"),
      node("code",s[key].ref+" = "+pretty(s[key].equals)));
  }
  panel.append(btn("Edit conditions",()=>conditions(s)));
  panel.append(node("p","Use inputs.field or an earlier step ID and field, like answer.answer."),
    btn("Edit step JSON",()=>rawEditor("Edit step JSON",s,d=>{
      if (!Object.hasOwn(config.methods,d.method) || !/^[A-Za-z][A-Za-z_0-9]{0,47}$/.test(d.id||"") ||
          typeof d.id!=="string" || d.id==="inputs" || plan.steps.some(other=>other!==s && other.id===d.id))
        throw Error("Use a unique step ID and a supported method.");
      $("dialog").close(); edit(()=>{plan.steps[selected]=d;});
    })));
}
function conditions(step) {
  const body=node("div"), rules=[];
  for (const [key,title] of [["when","Run only when"],["require","Stop unless"]]) {
    const label=node("label",title), path=node("input");
    path.placeholder="inputs.fault"; path.value=step[key]?.ref || "";
    label.append(path);
    const right=node("label","Equals"), value=node("input");
    value.value=step[key]?JSON.stringify(step[key].equals):"true";
    right.append(value);
    body.append(label,right);rules.push({key,path,value});
  }
  const apply=btn("Apply conditions",()=>{
    try {
      const next=clone(step);
      for (const {key,path,value} of rules) {
        if (path.value.trim()) next[key]={ref:path.value.trim(),equals:JSON.parse(value.value)};
        else delete next[key];
      }
      $("dialog").close(); edit(()=>{plan.steps[selected]=next;});
    } catch { $("dialogError").textContent='Use true, false, a number or text in double quotes.'; }
  },"primary");
  showDialog("Step conditions",node("p",'A blank field turns off a condition. Compare a value from inputs or an earlier step to true, false, a number or text in double quotes.'),body,apply);
}
function resultPanel(panel) {
  panel.append(node("h2","Workflow result"));
  if (report) {
    const banner = node("div",undefined,"banner "+(report.ok?"success":"failure"));
    const out = report.output;
    const extract=out?.mode==="extractive" && Array.isArray(out.citations);
    const title = extract && !out.answer ? "No supporting sentence found. Try words from the document." : !report.ok ? "Stopped at "+report.failed_step :
      (typeof out?.answer==="string" ? out.answer : typeof out?.pending==="number" ?
         "Pending alerts · "+out.pending : "Test complete");
    banner.append(node("strong",title),node("small",report.steps.filter(s=>s.status==="done").length+
      " steps ran · "+report.elapsed_ms+" ms"));
    panel.append(node("p", "Select a step to inspect its output."),banner);
    if (extract) {
      for (const citation of out.citations) {
        if (!citation || typeof citation.source!=="string" || !Number.isInteger(citation.part)) continue;
        banner.append(node("div","Source · "+citation.source+" · part "+citation.part));
      }
    }
    if (!report.ok) panel.append(node("p",message(report)));
    else panel.append(node("pre",pretty(out).slice(0,8192)),btn("Download full result",()=>download("result.json",out)));
  } else panel.append(node("p","Run a test to see what this workflow returns."));
  panel.append(node("h3","Return value"));
  const pick = node("select"); pick.setAttribute("aria-label","Output step");
  for (const s of plan.steps) pick.add(new Option(s.id+" · "+config.methods[s.method].title,s.id));
  if (![...pick.options].some(o=>o.value===plan.output)) pick.add(new Option(plan.output||"Choose a step",plan.output));
  pick.value=plan.output;
  pick.onchange=()=>edit(()=>{plan.output=pick.value;});
  panel.append(pick,field("Output path",plan,"output"),node("p","Return a whole step or a single field such as answer.values.0.value."));
}
function inspect() {
  for (const t of ["inputs","step","result"]) $(t+"Tab").setAttribute("aria-pressed",String(t===tab));
  const panel=$("panel");panel.replaceChildren();
  ({inputs:inputPanel,step:stepPanel,result:resultPanel})[tab](panel);
}
function message(result) {
  const reason = {
    invalid_boolean:"Use true or false for the flag, without quotes. No reading was saved.",
    batch_rejected:"No rows from this import were saved. Correct the flagged record and submit a new delivery.",
    invalid_request:"Check the field names, input types and question wording.",
    condition_failed:"A required condition was false. Inspect the previous step for rejected rows.",
    invalid_input:"A referenced field is missing or too large. Check the inputs and step order.",
    conflict:"An ID was reused with different data. Choose a new ID.",
    missing_output:"Choose an output that exists in this test.",
    response_limit:"Reduce the size of this step's result.",
    storage_error:"Check the available space and local storage permissions."
  };
  const issue=result.issue;
  const detail=issue ? [issue.record && "Record "+issue.record, issue.field, issue.reason].filter(Boolean).join(" · ") : "";
  return (reason[result.error] || "Check the step settings.")+(detail ? " "+detail : "");
}
async function run(action) {
  $("app").inert = true;
  note(action==="test"?"Testing in temporary storage…":"Checking references and permissions…");
  try {
    const result = await api(action,{plan,inputs});
    if (action==="test") {
      report=result;
      openTab("result",selected,true);
      note(result.ok?"Test complete · Temporary data removed.":"Stopped at "+result.failed_step+" · "+message(result),result.ok?"good":"bad");
    } else if (!result.ok) note(message(result),"bad");
    else note("Step order, references and arguments checked. Run a test to check values.","good");
  } catch(e) { note(e.message,"bad"); }
  finally { $("app").inert = false; }
}
$("check").onclick = ()=>run("check");
$("test").onclick = ()=>run("test");
function showDialog(title,...nodes) {
  $("dialogTitle").textContent=title;
  $("dialogError").textContent="";
  $("dialogBody").replaceChildren(...nodes);
  $("dialog").showModal();
}
$("close").onclick=()=>$("dialog").close();
$("save").onclick=()=>{
  const name=node("input");name.placeholder="weekly-sales";name.maxLength=64;
  name.setAttribute("aria-label","Workflow name");
  const save = btn("Save copy",async()=>{
    save.disabled=true;
    try {
      const result=await api("save",{name:name.value.trim(),plan});
      config.files=result.files;currentFile="file:"+name.value.trim();options();
      $("dialog").close();
      note("Saved "+currentFile.slice(5)+".pipeline.json · Export inputs separately to keep them.","good");
    } catch(e) { $("dialogError").textContent=e.message; }
    finally { save.disabled=false; }
  },"primary");
  showDialog("Save workflow copy",node("p","Only the steps and their settings are saved. Existing files are kept. Use a new name each time."),name,save);
  name.focus();
};
function download(name,value) {
  const url = URL.createObjectURL(new Blob([pretty(value)+"\n"],{type:"application/json"}));
  const link=node("a");link.href=url;link.download=name;link.click();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}
$("files").onclick=()=>{
  function importer(title, steps) {
    const label=node("label",title), file=node("input");
    file.type="file";file.accept=".json,application/json";
    file.onchange=async()=>{
      const f=file.files[0]; if (!f) return;
      file.value="";
      try {
        if (f.size>262144) throw Error("Choose a JSON file under 256 KiB.");
        const value=JSON.parse(await f.text());
        if (!value || value.constructor!==Object) throw Error("Expected a JSON object.");
        if (steps) {
          await api("check",{plan:value});
          if (!replaceOK()) return;
          setPlan({plan:value,inputs},"import");
          dirty=true;
          note("Workflow imported · Review the inputs before testing.");
        } else edit(()=>{inputs=value;tab="inputs";selected=-1;});
        $("dialog").close();
      } catch(e) { $("dialogError").textContent=e.message; }
    };
    label.append(file);return label;
  }
  const exportPlan = btn("Export workflow",async()=>{
    try { await api("check",{plan}); download("main.pipeline.json",plan); }
    catch(e) { $("dialogError").textContent=e.message; }
  });
  showDialog("Import / export",node("p","Workflow and input files are separate. Review settings for private data before sharing."),
    exportPlan,btn("Export inputs",()=>download("sample.json",inputs)),importer("Open workflow JSON",true),importer("Open input JSON",false));
};
(async()=>{
  try {
    config = await api("config");
    library();
    const chosen=sessionStorage.getItem("salt-home-task");
    sessionStorage.removeItem("salt-home-task");
    let choice;
    try { choice=JSON.parse(chosen); } catch { choice=null; }
    if (choice && Object.hasOwn(config.templates,choice.key) && choice.inputs?.constructor===Object) {
      const original=config.templates[choice.key];
      setPlan({plan:original.plan,inputs:choice.inputs},choice.key);
      dirty=JSON.stringify(original.inputs)!==JSON.stringify(inputs);
      note("From Home · Test with your current inputs. Export inputs to keep them.");
    } else {
      setPlan(config.templates.business,"business");
    }
    $("app").hidden=false;
    $("connection").textContent="Local session";
    $("connection").className="live";
  } catch(e) {
    $("connection").textContent="Offline";
    $("error").textContent=e.message; $("error").hidden=false;
  }
})();

function inboxPanel(key,data,refresh) {
  const box=node("div",undefined,"inbox");
  box.append(node("h3","Delivery inbox · "+data.waiting+" pending"),
    node("p","Drop new CSV, XLSX or JSON files here, or choose a file below."),
    node("code","salt-automate/"+key+".inbox/"),
    node("p","Use a new filename for each delivery. Up to 256 KiB per file."));
  if (data.warning) box.append(node("p",data.warning,"danger"));
  const file=node("input");
  file.id="deliveryFile";file.type="file";file.accept=".xlsx,.json,.csv";
  file.setAttribute("aria-label","Send a file to "+key);
  file.onchange=async()=>{
    const f=file.files[0];
    if (!f) return;
    file.value="";
    try {
      if (f.size>262144) throw Error("Choose a file under 256 KiB.");
      const bytes=new Uint8Array(await f.arrayBuffer());
      let raw="";
      for(let i=0;i<bytes.length;i+=8192) raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
      await refresh("upload",key,{filename:f.name,content:btoa(raw)});
    } catch(e) { $("dialogError").textContent=e.message; }
  };
  box.append(file);
  const access=node("div");
  const show=btn("Show local webhook",async()=>{
    if (access.childElementCount) {
      access.replaceChildren();show.textContent="Show local webhook";return;
    }
    try {
      const {url,token}=await api("credentials",{name:key},"/automate");
      access.append(node("p","Private to this inbox. The address and key expire when Studio closes. Keep the key out of shared scripts."),
        node("pre",url+"\nAuthorization: Bearer "+token+"\nContent-Type: application/json\nIdempotency-Key: order-001"),
        node("p","POST a full JSON input object. To check progress, GET the same address with /order-001 added, using the same key for authorization."));
      show.textContent="Hide local webhook";
    } catch(e) { $("dialogError").textContent=e.message; }
  });
  show.id="webhook";
  box.append(show,access);
  for(const delivery of data.recent) {
    const row=node("div",undefined,"delivery");
    row.append(node("span",delivery.key),node("strong",delivery.status));
    box.append(row);
  }
  return box;
}

$("connectors").onclick=()=>automations(true);
$("automate").onclick=()=>automations(false);
function automations(connect) {
  const name=node("input"), trigger=node("select"), jobs=node("select"), detail=node("div");
  name.id="jobName"; name.placeholder="branch-sales"; name.maxLength=48;
  for (const [label,sec] of [["Every minute",60],["Every 15 minutes",900],["Every hour",3600],
                             ["Every 24 hours",86400],["When the input file changes",0],["Connector inbox · files or apps","inbox"]]) {
    trigger.add(new Option(label,sec));
  }
  trigger.id="trigger";
  if(connect) trigger.value="inbox";
  const field=(text,input)=>{const n=node("label",text);n.append(input);return n;};
  const create=btn("Enable automation",()=>refresh("create",name.value.trim(),
    {plan,inputs,seconds:Number(trigger.value)||null,inbox:trigger.value==="inbox"}),"primary");
  create.id="enableJob";
  const form=node("details"), title=node("summary","Schedule this workflow");
  const help=node("p");
  trigger.onchange=()=>{
    const inbox=trigger.value==="inbox";
    title.textContent=inbox?"Connect this workflow":"Schedule this workflow";
    create.textContent=inbox?"Create inbox":"Enable automation";
    help.textContent=inbox?
      "The workflow waits for data. CSV and Excel replace the records in Inputs and keep your question. JSON supplies all inputs. Try Branch sales for a spreadsheet or Machine alerts for JSON.":
      "Save a private copy of the steps and inputs. It runs once now, then on your trigger. Later edits in the builder stay separate.";
  };
  trigger.onchange();
  form.open=connect;
  form.append(title,help,field("Name",name),field("Trigger",trigger),create);
  jobs.id="jobs";detail.id="jobDetail";
  const picker=field("Saved automations",jobs);
  const time=ts=>new Date(ts*1000).toLocaleString();
  let busy=false, stamp="";
  async function refresh(action="view",key=jobs.value,params={},silent=false) {
    if (busy) {
      if (!silent) $("dialogError").textContent="Refreshing. Try again in a moment.";
      return;
    }
    busy=true;
    if (!silent) { $("dialogError").textContent=""; create.disabled=true; }
    try {
      const data=await api(action,{name:key||null,...params},"/automate");
      if (!detail.isConnected || (silent && key!==jobs.value)) return;
      if (action==="create") {form.open=false;name.value="";}
      if(data.delivery) {
        $("dialogError").textContent=data.delivery.created ? "" : "Already received. No additional run queued.";
        delete data.delivery;
      }
      const signature=JSON.stringify([key,data]);
      if (signature===stamp && silent) return;
      stamp=signature;
      picker.hidden=!data.jobs.length;
      jobs.replaceChildren(...data.jobs.map(j=>new Option(j.name,j.name)));
      if (!data.jobs.length) {
        form.open=true;detail.replaceChildren(node("p","No active schedules in this workspace."));return;
      }
      if (!key) {
        const first=connect && data.jobs.find(x=>x.seconds===0);
        busy=false;return await refresh("view",first?first.name:jobs.value);
      }
      jobs.value=key;
      const j=data.jobs.find(x=>x.name===key);
      const state=j.paused?"Paused":({waiting:"Waiting for a delivery",done:"Completed",queued:"Queued",running:"Running",
                          retrying:"Waiting to retry",failed:"Stopped"}[j.status]);
      const status=node("div",state,"banner "+(j.error?"failure":"success"));
      status.id="jobStatus";
      detail.replaceChildren(status);
      if (data.warning) detail.append(node("p",data.warning,"danger"));
      if (data.inbox) {
        detail.append(inboxPanel(key,data.inbox,refresh));
        if (data.inbox.waiting && !j.paused && ["waiting","done"].includes(j.status))
          status.textContent="Delivery queued";
      }
      else if (j.seconds===null) detail.append(node("p","Watched file in this workspace"),
         node("code","salt-automate/"+j.name+".inputs.json"));
      else detail.append(node("p","Interval · "+j.seconds+" seconds"));
      if (!j.paused && (j.status==="retrying" || (j.seconds && j.status==="done")))
        detail.append(node("p","Next attempt · "+time(j.due)));
      if (j.error) {
        const reason=j.error==="invalid_file"?"Waiting for a valid JSON input file under 256 KiB.":
          j.error==="interrupted"?"Three attempts were interrupted. Check the machine before retrying.":
          message(j);
        detail.append(node("p",reason,"danger"));
      }
      const controls=node("div",undefined,"row");
      const control=(text,action)=>{
        const b=btn(text,()=>{
          if (action==="skip" && !confirm("Leave this delivery failed and continue to the next? Earlier writes will remain.")) return;
          if (action==="now" && ["failed","retrying"].includes(j.status) &&
              !confirm("Start a new run with current inputs? Earlier writes will remain.")) return;
          refresh(action,key);
        });
        b.id="job-"+action;controls.append(b);
      };
      if (j.status!=="failed") control(j.paused?"Resume":"Pause",j.paused?"resume":"pause");
      if (j.status==="failed") control("Retry saved run","retry");
      if (data.inbox && j.status==="failed") control("Skip failed delivery","skip");
      if (!data.inbox && !j.paused && j.status!=="running") control("Run now","now");
      detail.append(controls);
      if (data.preview!==null) {
        let output=data.preview;
        try {output=pretty(JSON.parse(output));} catch { /* truncated preview */ }
        detail.append(node("h3",j.error?"Input to correct":"Latest output"),node("pre",output));
      }
      detail.append(node("h3","Recent attempts"));
      const list=node("div",undefined,"attempts");
      for (const entry of data.history) {
        const row=node("div");
        row.append(node("strong",entry.status+" · attempt "+entry.attempt),node("small",time(entry.started)));
        if (entry.error) row.append(node("p",[entry.step,entry.error].filter(Boolean).join(" · "),"danger"));
        list.append(row);
      }
      detail.append(list);
    } catch(e) {if (detail.isConnected) $("dialogError").textContent=e.message;}
    finally {busy=false;create.disabled=false;}
  }
  jobs.onchange=()=>refresh();
  showDialog(connect?"SALT Connectors":"SALT Automate",node("p","Keep Studio running on this computer. It can work with the browser closed. Pausing lets a running job finish."),
    form,picker,detail);
  const timer=setInterval(()=>refresh("view",jobs.value,{},true),2000);
  $("dialog").addEventListener("close",()=>clearInterval(timer),{once:true});
  refresh();
}

$("guide").onclick=()=>{
  const question=node("input"), label=node("label","What do you want to do?");
  question.id="guideQuestion";question.maxLength=320;question.placeholder="How do I automate a sales report?";
  label.append(question);
  const examples=node("div",undefined,"row"), result=node("div");
  result.setAttribute("role","status");
  const choices={business:"Branch sales",machine:"Machine alerts",documents:"Document search"};
  const submit=btn("Ask",async()=>{
    const q=question.value.trim();
    if (!q || submit.disabled) return;
    submit.disabled=true;question.disabled=true;examples.inert=true;
    result.replaceChildren(node("p","Reading the local guides…"));
    try {
      const reply=await api("ask",{question:q},"/ask");
      result.replaceChildren(node("p",reply.answer,"guideAnswer"));
      const key=reply.workflow;
      if (Object.hasOwn(choices,key) && config.templates[key]) {
        const open=btn("Open "+choices[key],()=>{
          if (!replaceOK()) return;
          $("dialog").close();
          setPlan(config.templates[key],key);
        },"primary");
        open.id="guideOpen";
        result.append(open,node("p","Opens sample inputs. Choose Run test when ready."));
      }
      if (reply.source) {
        const evidence=node("details");
        evidence.append(node("summary","Source · "+reply.source),node("pre",reply.excerpt));
        result.append(evidence);
      }
    } catch(e) {result.replaceChildren(node("p",e.message,"danger"));}
    finally {submit.disabled=false;question.disabled=false;examples.inert=false;}
  },"primary");
  submit.id="guideSubmit";
  question.oninput=()=>result.replaceChildren();
  question.onkeydown=e=>{if(e.key==="Enter") submit.click();};
  for (const [caption,prompt] of [["Sales","Compare branch sales"],["Machines","Machine alerts workflow"],
                                  ["Documents","Search my documents"],["About SALT","What is SALT?"]]) {
    examples.append(btn(caption,()=>{question.value=prompt;submit.click();}));
  }
  showDialog("Ask SALT",node("p","This offline guide answers questions about SALT and suggests workflows. It cannot read your orders or files."),label,submit,examples,result);
  question.focus();
};
