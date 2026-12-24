const list = document.querySelector("aside"), detail = document.querySelector("article");
const search = document.querySelector("input[type=search]"), bar = document.querySelector("nav");
const id = key => document.getElementById(key);
let inbox = [], job = null;
const names = {NEEDS_HUMAN:"Human review", DRAFT_FOR_APPROVAL:"Draft", NO_REPLY:"No reply", SUPERSEDED:"Superseded"};
const filters = {All:r=>true,Urgent:r=>r.priority==="urgent"};
for(const key in names) filters[names[key]] = r => r.route===key;
let active="All";
function el(parent,name,text,cls){
  const e=document.createElement(name);
  if(cls)e.className=cls;
  if(text)e.textContent=text;
  parent.append(e);
  return e;
}
function badge(row,r){
  const urgent=r.priority==="urgent";
  el(row,"span",urgent?"Urgent":names[r.route],"tag "+(urgent?"urgent":r.route));
}
function block(title,body,cls=""){
  const div=el(detail,"div","","block "+cls);
  el(div,"h3",title);
  el(div,"p",body);
}
function openItem(r,b){
  for(const button of list.children) button.setAttribute("aria-current",button===b);
  detail.replaceChildren();
  const title=el(detail,"div","","row");
  el(title,"h2",r.subject || "(No subject)");
  badge(title,r);
  el(detail,"div",[r.id,r.received.replace("T"," "),r.case_id,r.category.replaceAll("_"," ")].filter(Boolean).join("  ·  "),"meta");
  block("Incoming email",r.body);
  block(r.priority==="urgent"?"Urgent human review":r.route==="DRAFT_FOR_APPROVAL"?"Draft for approval":names[r.route],r.reason,"note");
  if(r.draft) block("Unsent reply",r.draft,"note reply");
  const related = inbox.filter(x=>r.case_id && x.case_id===r.case_id && x!==r);
  if(related.length){
    el(detail,"h3","Other messages in this case");
    for(const x of related){
      const button=el(detail,"button",x.id+" · "+x.subject);
      button.onclick=()=>{active="All";search.value="";show(x.id);};
    }
  }
  const events=el(detail,"details");
  el(events,"summary","Decision history ("+r.events.length+")");
  events.open=true;
  const steps=el(events,"ol");
  for(const event of r.events){
    const li=el(steps,"li");
    el(li,"b",event.state.toLowerCase().replaceAll("_"," "));
    el(li,"span",event.reason);
  }
  detail.scrollTop=0;
}
function show(select){
  list.replaceChildren();
  detail.replaceChildren();
  const q=search.value.trim().toLowerCase();
  for (const b of bar.querySelectorAll("button")) b.setAttribute("aria-pressed",active===b.dataset.name);
  const visible=inbox.filter(r=>filters[active](r) && [r.subject,r.id,r.body,r.case_id,r.category,r.reason].join(" ").toLowerCase().includes(q));
  visible.sort((a,b)=>Number(b.priority==="urgent")-Number(a.priority==="urgent"));
  let chosen;
  for(const r of visible){
    const b=el(list,"button");
    const top=el(b,"div","","row");
    el(top,"b",r.subject || "(No subject)");
    badge(top,r);
    el(b,"div",[r.id,r.received.slice(11,16),r.case_id].filter(Boolean).join("  ·  "),"meta");
    b.onclick=()=>openItem(r,b);
    if(!chosen || r.id===select)chosen=b;
  }
  if(chosen){
    chosen.click();
    list.scrollTop=chosen.offsetTop-list.firstChild.offsetTop;
  }else{
    el(detail,"p","No matching emails. Try another filter or search.");
    el(detail,"button","Reset filters").onclick=()=>{active="All";search.value="";show();};
  }
}
for(const [name,filter] of Object.entries(filters)){
  const b=document.createElement("button");
  b.dataset.name=name;
  b.textContent=name;
  el(b,"span","0");
  b.onclick=()=>{active=name;show();};
  bar.insertBefore(b,search);
}
search.oninput=()=>show();

function status(text, state="done") {
  id("status").textContent=text;
  id("status").className=state;
  id("spin").hidden=state!=="busy";
}
function reset() {
  if(job){
    clearTimeout(job.timer);
    job.worker?.terminate();
    job=null;
  }
  inbox=[];
  active="All";
  search.value="";
  detail.replaceChildren();
  list.replaceChildren();
  id("results").hidden=id("reports").hidden=true;
  for(const a of id("reports").querySelectorAll("a[href]")){
    URL.revokeObjectURL(a.href);
    a.removeAttribute("href");
  }
}
function present(result,source){
  inbox=result.rows;
  for(const b of bar.querySelectorAll("button")){
    b.querySelector("span").textContent=inbox.filter(filters[b.dataset.name]).length;
  }
  for(const link of ["csv","md"]){
    const a=id(link);
    const blob=new Blob([result[a.download]],{type:link==="csv"?"text/csv;charset=utf-8":"text/markdown;charset=utf-8"});
    a.href=URL.createObjectURL(blob);
  }
  id("results").hidden=id("reports").hidden=false;
  status(source+" · "+inbox.length+(inbox.length===1?" email processed":" emails processed"));
  show();
}
async function run(file){
  reset();
  const current=job={};
  const fail=message=>{
    if(job!==current)return;
    reset();
    status(message,"error");
  };
  if(file && file.size>2*1024*1024)return fail("File too large. Choose a JSON export up to 2 MiB.");
  const source=file?"Your file":"Sample inbox";
  status("Loading Python and SQLite for "+source.toLowerCase()+"…","busy");
  current.timer=setTimeout(()=>fail("Run timed out. Try again or use a smaller export."),90000);
  try{
    const input=file || await fetch("sample.json").then(r=>{
      if(!r.ok) throw Error();
      return r.blob();
    });
    if(job!==current)return;
    const worker=current.worker=new Worker("worker.js");
    worker.onerror=e=>{e.preventDefault();fail("Could not start the agent. Reload this page or run the CLI.");};
    worker.onmessage=async ({data})=>{
      if(job!==current)return;
      if(data.error)return fail(data.error);
      if(data.ready){
        status("Processing "+source.toLowerCase()+" locally…","busy");
        try{
          const raw=await input.text();
          if(job===current)worker.postMessage(raw);
        }catch{fail("Could not read the file. Select it again.");}
        return;
      }
      reset();
      present(data,source);
    };
  }catch{fail("Unable to start. Check your connection or select another file.");}
}
id("upload").onclick=()=>id("file").click();
id("file").onchange=e=>{
  const file=e.target.files[0];
  e.target.value="";
  if(file)run(file);
};
id("sample").onclick=()=>run();
id("clear").onclick=()=>{reset();status("Results cleared. Choose a JSON file or run the sample.");};
run();
