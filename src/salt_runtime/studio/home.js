"use strict";
const $ = id => document.getElementById(id);
const put = (id, value) => { $(id).textContent = value; };
const example = window.saltPreview;
const token = example ? null : location.hash.slice(1) || sessionStorage.getItem("salt");
if (!example) {
  if (token) sessionStorage.setItem("salt", token);
  history.replaceState(null, "", "/home");
}
const tasks = {
  business: ["Compare sales","Find the leading branch","Data · Compute","Which branch sold more?",
    "These three orders come from two branches. SALT groups the orders by branch and adds the amounts in cents.",
    "M4 20V4M4 20H21M8 16v-4M13 16V7M18 16v-7"],
  documents: ["Search documents","Get an answer with a source","Retrieval · Embeddings","Find an answer in a handbook",
    "SALT looks for a matching sentence in the passage. If it cannot support an answer, it says so.",
    "M14 3H5v18h7M14 3v5h5l-5-5M19 8v2M8 8h3M8 12h3M20 16a4 4 0 1 1-8 0 4 4 0 1 1 8 0M19 19l3 3"],
  machine: ["Test an alert","Simulate a machine signal","Events · Monitor","Should a pump send an alert?",
    "A simulated pump reports a fault flag. SALT records the reading and queues a local alert only if the flag is on. No equipment is connected.",
    "M2 12h5l3-9 4 18 3-9h5"],
  connect: ["Connect two apps","Pass a stock alert to a desk","Connect · Cache","Send one low-stock notice",
    "A shop finds the item with the least stock. SALT delivers a notice to a separate desk app, checks the handbook and repeats the stock calculation.",
    "M3 4h7v6H3zM14 14h7v6h-7zM10 7h7v4M14 17H7v-4"],
  resume: ["Resume a job","Recover after an interruption","Core · SQLite","Continue after a power cut",
    "SALT pauses a three-label job after the first label, then resumes from saved progress. A final run checks whether any work was repeated.",
    "M3 10a9 9 0 1 1 2 8M3 4v6h6M12 7v6l4 2"]
};
const software = {
  connect: 'from salt_runtime.services.kit import demo\n\nresult = demo()\nprint(result["delivery"])\nprint(result["guidance"]["answer"])',
  resume: 'import json\nfrom pathlib import Path\nfrom tempfile import TemporaryDirectory\nfrom salt_runtime import execute\n\nwith TemporaryDirectory() as folder:\n    job = Path(folder) / "labels.slt"\n    db = Path(folder) / "labels.db"\n    job.write_text(json.dumps(dict(version=1,\n        operation="uppercase", items=["A", "B", "C"])))\n    execute(job, db, max_items=1)\n    print(execute(job, db)["newly_processed"])'
};
let config, templates, active, inputs, busy=false;
function node(tag, text) {
  const el=document.createElement(tag);
  if (text!==undefined) el.textContent=text;
  return el;
}
async function post(path, body, binary=false) {
  if (example) throw Error("Open the Windows kit for live tools.");
  const response=await fetch(path,{method:"POST",headers:{
    "Content-Type":"application/json","Authorization":"Bearer "+token
  },body:JSON.stringify(body)});
  if (!response.ok) {
    const problem=await response.json();
    throw Error(problem.error || "Open the current link printed by Studio.");
  }
  return binary ? response.blob() : response.json();
}
function controls() {
  const box=$("fields"); box.replaceChildren();
  function field(parent, title, tag, value, update) {
    const row=node("label",title), input=node(tag);
    input.required=true;
    input.disabled=!!example;
    if (tag==="select") {
      input.add(new Option("Fault reported","true"));
      input.add(new Option("No fault","false"));
    } else input.maxLength=tag==="textarea"?2048:320;
    input.value=value;
    input.oninput=()=>{update(input.value);clearResult();};
    row.append(input);parent.append(row);return input;
  }
  if (active==="business") {
    const sales=node("div");sales.className="sales";box.append(sales);
    inputs.records.forEach((r,i)=>{
      const input=field(sales,r.branch+" · R","input",r.sales,v=>{r.sales=v;});
      input.id="amount"+i;
      input.inputMode="decimal";
      input.pattern="[0-9]{1,15}([.][0-9]{1,2})?";
      input.title="Enter an amount such as 1200.50 with no spaces or currency symbol.";
    });
  } else if(active==="documents") {
    field(box,"Handbook passage","textarea",inputs.passage,v=>{inputs.passage=v;}).id="passage";
    field(box,"Question","input",inputs.question,v=>{inputs.question=v;}).id="query";
  } else if(active==="machine") {
    field(box,"Signal from pump 01","select",String(inputs.fault),v=>{inputs.fault=v==="true";}).id="signal";
  } else {
    box.append(node("p",active==="connect"?"Sample stock · 6 tins of paint, 2 brushes and 90 bolts.":"Example labels · Acornhoek, Polokwane and Tzaneen."));
  }
}
function clearResult() {
  $("raw").open=false;
  $("raw").hidden=$("result").hidden=true;
  put("output","");put("headline","");put("summary","");
}
function select(key) {
  if (busy) return;
  active=key;
  const info=tasks[key];
  inputs=structuredClone(config.samples[key]||{});
  for (const b of $("tasks").children) b.setAttribute("aria-pressed",b.dataset.key===key);
  put("group",info[2]);put("title",info[3]);put("description",info[4]);
  clearResult();controls();
  const editable=Object.hasOwn(config.samples,key);
  $("builder").hidden=$("starter").hidden=$("restore").hidden=!editable||!!example;
  $("develop").open=false;put("copy","Copy Python");put("downloadStatus","");
  put("recipe",editable?"This Python example runs the original sample. Open the builder to change the steps, or use SALT Structure to download a new project with its own tests.":"This Python example runs in temporary storage. Use it to explore the library before connecting your own data.");
  put("code",software[key]||('from tempfile import TemporaryDirectory\nfrom salt_runtime import SALT\nfrom salt_runtime.services.structure import template\n\nwith TemporaryDirectory() as folder:\n    app = SALT(folder)\n    plan, inputs = template("'+key+'")\n    result = app.pipeline(plan, inputs)\n    print(result["output"])'));
  put("requirements","Python snippets need SALT installed. Project ZIPs contain only the fictional defaults and can run beside the Windows kit.");
}
function present(label, headline, explanation, warn=false) {
  $("result").className=warn?"warn":"";
  put("label",label);put("headline",headline);put("summary",explanation);
  $("result").hidden=false;
}
function describe(key, report) {
  const result=report.output??report;
  const label=example?"Recorded result":"Example complete";
  if (report.ok===false) {
    present("Example stopped","Check the inputs","The "+report.failed_step+" step could not finish. Try resetting the example.",true);
  } else if (key==="business") {
    const best=result.values;
    const cents=value=>{
      const [r,c]=value.split(".");
      return "R"+BigInt(r).toLocaleString("en-US")+"."+c;
    };
    present(label,best.map(x=>x.group).join(" and ")+(best.length>1?" tied at ":" led with ")+cents(best[0].value),
      result.rows+" unique orders counted. "+(best.length>1?"Both branches reached the same total.":best[0].count+" came from "+best[0].group+".")+" Open the full result for the calculations.");
  } else if (key==="documents") {
    const src=result.citations[0];
    present(label,result.answer||"No supported answer",src?"Source · "+src.source+" · passage "+src.part:"Try a shorter question or add the missing information to the passage.",!src);
  } else if(key==="machine") {
    present(label,result.pending===1?"One local alert queued":"No alert needed",
      "SALT saved the reading in temporary storage. "+(result.pending?"The simulated pump reported a fault.":"The pump did not report a fault.")+" No external message was sent.");
  } else if(key==="connect") {
    present(label,result.delivery.delivered+" notice delivered · "+result.low_stock.quantity+" brushes left",
      "The desk acknowledged "+result.delivery.acknowledged+" notice. The repeat calculation scanned "+result.compute.repeat_scan+" rows. "+result.guidance.answer);
  } else {
    present(label,result.resumed+" labels finished after restart",result.first+" label finished before the interruption. The last run repeated "+result.repeated+" labels.");
  }
  put("output",JSON.stringify(report,null,2));$("raw").hidden=false;
}
function lock(value) {
  busy=value;
  for (const el of document.querySelectorAll("#tasks button,#trial button,#fields input,#fields select,#fields textarea,#starter")) el.disabled=value;
  if (example) for (const el of document.querySelectorAll("#fields input,#fields select,#fields textarea")) el.disabled=true;
}
$("trial").onsubmit=async e=>{
  e.preventDefault();
  if (busy) return;
  clearResult();lock(true);put("run","Running…");
  try {
    const result=example?example.results[active]:templates[active]?
      await post("/pipeline",{action:"test",plan:templates[active].plan,inputs}):
      await post("/home",{action:"run",task:active});
    describe(active,result);
  } catch(err) {present("Unable to run","Check the local session",err.message,true);}
  finally {lock(false);put("run",example?"Show result":"Run example");}
  if (matchMedia("(max-width:850px)").matches) $("result").scrollIntoView({block:"nearest"});
};
$("restore").onclick=()=>select(active);
$("builder").onclick=()=>{
  if (!$("trial").reportValidity()) return;
  sessionStorage.setItem("salt-home-task",JSON.stringify({key:active,inputs}));
  location.assign("/builder");
};
$("starter").onclick=async()=>{
  if (busy) return;
  lock(true);
  try {
    const blob=await post("/home",{action:"starter",task:active},true);
    const url=URL.createObjectURL(blob);
    const link=node("a");link.href=url;link.download="salt-"+active+".zip";link.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
    put("downloadStatus","Extract the ZIP into the kit folder, beside Start-SALT.cmd. Open the new project folder and double-click Run-Project.cmd. With SALT installed, you can also run python main.py.");
  }catch(err){put("downloadStatus",err.message);}
  finally{lock(false);}
};
$("copy").onclick=async()=>{
  try {await navigator.clipboard.writeText($("code").textContent);put("copy","Copied");}
  catch {const range=document.createRange();range.selectNodeContents($("code"));getSelection().removeAllRanges();getSelection().addRange(range);put("copy","Select Copy");}
};
function filter(){
  const term=$("filter").value.trim().toLowerCase();
  const results=$("matches");results.replaceChildren();
  for(const [name,description] of Object.entries(config.methods).sort()) {
    if (!(name+" "+description).toLowerCase().includes(term)) continue;
    const row=node("div");row.className="method";
    row.append(node("code",name),node("span",description));results.append(row);
  }
  if (!results.children.length) results.append(node("p","No match. Try a shorter term."));
}
$("filter").oninput=filter;
$("guide").onclick=()=>{$("askDialog").showModal();$("question").focus();};
$("close").onclick=()=>$("askDialog").close();
let questionId=0;
$("askForm").onsubmit=async e=>{
  e.preventDefault();
  const id=++questionId;
  $("source").hidden=true;$("source").open=false;put("reply","Searching guides…");
  try {
    const r=await post("/ask",{question:$("question").value});
    if (id!==questionId) return;
    put("reply",r.answer);
    if(r.source){put("citation",r.source);put("excerpt",r.excerpt);$("source").hidden=false;}
  }catch(err){if(id===questionId)put("reply",err.message);}
};
async function start(){
  try {
    if (example) {
      $("fileStart").hidden=$("nav").hidden=$("guide").hidden=true;
      put("mode","Saved example");put("run","Show result");
      put("foot","Preview only. Use Start-SALT.cmd in the Windows kit for editable examples, the builder and the offline guide.");
    }
    config=example?example.catalog:await post("/home",{action:"catalog"});
    templates=example?{}:(await post("/pipeline",{action:"config"})).templates;
    put("version","SALT "+config.version+(example?" · Home preview":" · Local session"));
    put("total",Object.keys(config.methods).length+" methods");
    for (const [key,[title,sub,,,path]] of Object.entries(tasks)) {
      const b=node("button");b.className="task";b.dataset.key=key;
      const icon=document.createElementNS("http://www.w3.org/2000/svg","svg");
      const line=document.createElementNS(icon.namespaceURI,"path");line.setAttribute("d",path);
      icon.setAttribute("viewBox","0 0 24 24");icon.setAttribute("aria-hidden","true");icon.append(line);
      const label=node("span",title);label.append(node("small",sub));b.append(icon,label);
      b.onclick=()=>select(key);$("tasks").append(b);
    }
    for(const q of ["What is SALT?","How do I resume after a power cut?","What is an embedding?"]){
      const b=node("button",q);b.onclick=()=>{$("question").value=q;$("askForm").requestSubmit();};$("suggest").append(b);
    }
    filter();select("business");$("workspace").hidden=false;
  } catch(err) {put("offline","Studio could not start. "+err.message);$("offline").hidden=false;}
}
start();
