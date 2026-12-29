"use strict";
const el=id=>document.getElementById(id);
const token=sessionStorage.getItem("salt");
const orders=[["001","Acornhoek","1200.50"],["002","Polokwane","1800.00"],["003","Acornhoek","900.00"],["003","Acornhoek","900.00"]];
const questions=["Which branch sold the most?","Total sales by branch","Average sales","How many orders?","Which branch sold the least?"];
const keys=["id","branch","sales"];
const aliases={id:["id","orderid","ordernumber","invoicenumber","invoiceid"],branch:["branch","store","location","outlet"],sales:["sales","amount","total","amountzar","salesamount"]};
let data=null, demo=false, report=null;
function node(tag,text){
  const n=document.createElement(tag);
  if(text!==undefined)n.textContent=text;
  return n;
}
function row(parent,cells,tag="td"){
  const tr=node("tr");
  for(const text of cells)tr.append(node(tag,text));
  parent.append(tr);
}
function money(value){
  const [whole,part]=value.split(".");
  return "R"+BigInt(whole).toLocaleString("en-US")+"."+part;
}
function resetResult(){
  report=null;
  el("findings").hidden=el("save").hidden=true;
  el("empty").hidden=false;
  for(const name of ["answer","subject","counts","breakdown","source","note"])el(name).replaceChildren();
}
function reset(){
  resetResult();
  data=null;demo=false;
  el("mapping").hidden=el("clear").hidden=true;
  for(const key of keys)el(key).replaceChildren();
  el("loaded").textContent="";
  el("question").value=questions[0];
}
function lock(on){
  for(const control of document.querySelectorAll("#controls button,#controls input,#controls select"))control.disabled=on;
  el("calculate").textContent=on?"Checking…":"Check and answer";
}
async function request(body){
  const response=await fetch("/sales",{method:"POST",headers:{"Content-Type":"application/json","Authorization":"Bearer "+token},body:JSON.stringify(body)});
  const value=await response.json();
  if(!response.ok)throw Error(value.error||"Reopen Studio from the console.");
  return value;
}
function display(heading,warning){
  el("empty").hidden=true;
  el("findings").hidden=false;
  el("findings").classList.toggle("warning",warning);
  el("source").textContent=demo?"Fictional sample":"Local CSV";
  el("subject").textContent=heading;
  el("findings").focus({preventScroll:true});
  if(matchMedia("(max-width:850px)").matches)el("findings").scrollIntoView({block:"start"});
}
async function load(sample){
  const file=el("file").files[0];
  reset();
  if(!sample&&!file)return;
  demo=sample;
  el("clear").hidden=false;
  lock(true);
  try{
    let csv;
    if(sample){
      el("file").value="";
      el("style").value="standard";
      csv=btoa(["Order ID,Branch,Sales",...orders.map(r=>r.join(","))].join("\n"));
    }else{
      if(!/\.csv$/i.test(file.name)||!file.size||file.size>262144)throw Error("Choose a CSV between 1 byte and 256 KiB.");
      const bytes=new Uint8Array(await file.arrayBuffer());
      let text="";
      for(let offset=0;offset<bytes.length;offset+=8192)text+=String.fromCharCode(...bytes.subarray(offset,offset+8192));
      csv=btoa(text);
    }
    data={csv,style:el("style").value};
    const info=await request(data);
    for(const key of keys){
      const select=el(key);
      select.add(new Option("Choose a column",""));
      for(const name of info.columns)select.add(new Option(name,name));
      const matched=info.columns.filter(name=>aliases[key].includes(name.toLowerCase().replace(/[ _-]/g,"")));
      if(matched.length===1)select.value=matched[0];
    }
    el("mapping").hidden=false;
    el("loaded").textContent=(demo?"Fictional sample":"Local file")+" · "+info.count+" records. Check the matches below.";
  }catch(error){data=null;el("loaded").textContent=error.message;}
  finally{lock(false);}
}
function show(result){
  for(const [label,key] of [["Rows read","total"],["Unique orders","inserted"],["Repeats skipped","duplicates"]]){
    const box=node("div",label);box.append(node("b",result[key]));el("counts").append(box);
  }
  if(result.rejected){
    display("Check the file before using totals",true);
    el("answer").textContent=result.rejected+" rejected. Correct the CSV and choose it again. Record 1 is the first nonblank entry below the header.";
    const list=node("ol");
    const reasons={required:"Missing value",key_conflict:"Order ID already used with a different branch or amount",invalid_money:"Use a nonnegative amount with up to two decimal places",key_too_long:"Order ID exceeds 160 bytes"};
    for(const issue of result.issues)list.append(node("li","Record "+issue.record+" · "+(reasons[issue.code]||"Check this record")+(issue.field?" ("+el(issue.field).value+")":"")));
    el("breakdown").append(list);
    if(result.rejected>50)el("note").textContent="Showing the first 50 issues.";
    return;
  }
  display(result.question,false);
  for(const item of result.values){
    const value=result.metric==="count"?item.value+(item.value===1?" order":" orders"):money(item.value);
    el("answer").append(node("strong",(item.group?item.group+" · ":"")+value));
  }
  el("breakdown").append(node("h3","Total sales · "+money(result.sales)));
  const table=node("table");
  row(table,["Branch","Orders","Sales"],"th");
  for(const b of result.branches)row(table,[b.group,b.count,money(b.value)]);
  el("breakdown").append(table);
  el("note").textContent="One order per ID. Matching IDs with the same branch and amount count once. Branch names are case-sensitive. Averages show four decimal places.";
  report={source:demo?"Fictional sample":"Local CSV",currency:"ZAR",...result};
  el("save").hidden=false;
}
el("mapping").onsubmit=async event=>{
  event.preventDefault();
  if(!data)return;
  resetResult();lock(true);
  try{
    const columns=Object.fromEntries(keys.map(k=>[k,el(k).value]));
    show(await request({...data,columns,question:el("question").value}));
  }catch(error){display("Unable to calculate",true);el("answer").textContent=error.message+" Try a suggested question or check the file.";}
  finally{lock(false);}
};
el("save").onclick=()=>{
  if(!report)return;
  const link=node("a");
  link.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
  link.download="salt-sales.json";link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1500);
};
el("file").onclick=()=>{el("file").value="";reset();};
el("file").onchange=()=>load(false);
el("style").onchange=()=>load(false);
el("sample").onclick=()=>load(true);
el("clear").onclick=()=>{el("file").value="";reset();el("file").focus();};
for(const key of [...keys,"question"])el(key).oninput=resetResult;
for(const key of keys)el(key).onchange=resetResult;
for(const question of questions){
  const button=node("button",question);
  button.type="button";
  button.onclick=()=>{el("question").value=question;resetResult();el("mapping").requestSubmit();};
  el("choices").append(button);
}
for(const order of orders)row(el("exampleRows"),order);
window.addEventListener("pagehide",()=>{el("file").value="";reset();});
