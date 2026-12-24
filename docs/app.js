const list = document.querySelector("aside"), detail = document.querySelector("article");
const search = document.querySelector("input"), bar = document.querySelector("nav");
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
  el(title,"h2",r.subject);
  badge(title,r);
  el(detail,"div",[r.id.toUpperCase(),r.received.slice(11,16)+" IST",r.case_id,r.category.replaceAll("_"," ")].filter(Boolean).join("  ·  "),"meta");
  block("Incoming email",r.body);
  block(r.priority==="urgent"?"Urgent human review":r.route==="DRAFT_FOR_APPROVAL"?"Draft for approval":names[r.route],r.reason,"note");
  if(r.draft) block("Unsent reply",r.draft,"note reply");
  const related = inbox.filter(x=>r.case_id && x.case_id===r.case_id && x!==r);
  if(related.length){
    el(detail,"h3","Other messages in this case");
    for(const x of related){
      const button=el(detail,"button",x.id.toUpperCase()+" · "+x.subject);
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
    el(top,"b",r.subject);
    badge(top,r);
    el(b,"div",[r.id.toUpperCase(),r.received.slice(11,16),r.case_id].filter(Boolean).join("  ·  "),"meta");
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
  el(b,"span",String(inbox.filter(filter).length));
  b.onclick=()=>{active=name;show();};
  bar.insertBefore(b,search);
}
search.oninput=()=>show();
show();
