const $ = id => document.getElementById(id);
const types = {tasks:"待办事项", notes:"思考随笔"};
const blank = () => ({tasks:[], meals:[], notes:[]});
const dateKey = d => [d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-");
let date = new Date(), month = new Date(date.getFullYear(),date.getMonth(),1);
let days = {}, view = "assistant", edit, busy = false, ready = false;
let revision = "";
const narrowLayout = matchMedia("(max-width: 680px)");
const sidebarPreference = "dayfolio-sidebar-collapsed";
function setSidebar(open, moveFocus=false){
  const drawer=open && narrowLayout.matches;
  $("sidebar").hidden=!open;
  $("showSidebar").hidden=open;
  $("sidebarShade").hidden=!drawer;
  document.body.classList.toggle("sidebar-collapsed",!open);
  document.body.classList.toggle("drawer-open",drawer);
  document.querySelector("main").inert=drawer;
  for(const id of ["hideSidebar","showSidebar"])$(id).setAttribute("aria-expanded",String(open));
  if(moveFocus)$(open?"hideSidebar":"showSidebar").focus({preventScroll:true});
}
function toggleSidebar(open){
  if(!narrowLayout.matches)localStorage.setItem(sidebarPreference,String(!open));
  setSidebar(open,true);
}
function closeDrawer(){
  if(document.body.classList.contains("drawer-open"))setSidebar(false,true);
}
function applySidebarLayout(){
  setSidebar(!narrowLayout.matches && localStorage.getItem(sidebarPreference)!=="true");
}
$("hideSidebar").onclick=()=>toggleSidebar(false);
$("showSidebar").onclick=()=>toggleSidebar(true);
$("sidebarShade").onclick=closeDrawer;
document.addEventListener("keydown",event=>{
  if(event.key==="Escape" && !document.querySelector("dialog[open]"))closeDrawer();
});
narrowLayout.addEventListener("change",applySidebarLayout);
applySidebarLayout();

async function loadDays(){
  const response=await fetch("/api/journal",{cache:"no-store"});
  if(!response.ok)throw Error("读取失败");
  const data=await response.json();
  revision=data.revision; days=data.days; indexHistory();
}
function el(tag,text,cls) {
  const node=document.createElement(tag);
  if(text!==undefined) node.textContent=text;
  if(cls) node.className=cls;
  return node;
}
let activeTag = "";
let historyIndex = [];
const drafts = new Map();
function pick(d) {closeDrawer();if(view==="history")view="assistant";date=d; month=new Date(d.getFullYear(),d.getMonth(),1);render();}
$("journalHome").onclick=()=>{view="assistant";pick(new Date())};
function renderCalendar() {
  $("month").textContent=month.toLocaleDateString("zh-CN",{year:"numeric",month:"long"});
  const grid=$("calendar");grid.replaceChildren();
  for(let i=0;i<(month.getDay()+6)%7;i++) grid.append(el("span"));
  const last=new Date(month.getFullYear(),month.getMonth()+1,0).getDate();
  for(let n=1;n<=last;n++){
    const d=new Date(month.getFullYear(),month.getMonth(),n),key=dateKey(d),btn=el("button",n);
    btn.classList.toggle("selected", key===dateKey(date));
    btn.classList.toggle("has-data",Object.keys(types).some(kind=>days[key]?.[kind]?.length));
    btn.setAttribute("aria-label",key);btn.onclick=()=>pick(d);grid.append(btn);
  }
}
function render(){
  const page=days[dateKey(date)]||blank();
  $("date").textContent=date.toLocaleDateString("zh-CN",{month:"long",day:"numeric"});
  $("weekday").textContent = date.getFullYear() + " 年 · " + date.toLocaleDateString("zh-CN", {weekday:"long"});
  document.querySelectorAll("[data-view]").forEach(btn=>{if(btn.dataset.view===view)btn.setAttribute("aria-current","page");else btn.removeAttribute("aria-current")});
  const reviewing = view === "history";
  $("history").hidden = !reviewing;
  $("dayHeading").hidden = view !== "assistant";
  document.querySelector('[data-panel="notes"]').hidden = view !== "notes";
  window.journalAI?.syncChecks();
  $("thought").value = drafts.get(dateKey(date)) || "";
  updateCapture();
  if (reviewing) {
    renderHistory();
  }
  renderTodos();
  const notes=$("notes");
  notes.replaceChildren();
  if(!page.notes.length)notes.append(el("p","暂无随笔","empty"));
  for(const item of page.notes){
    const entry=el("button",undefined,"entry");
    const stamp=el("time",dateKey(date),"note-day");
    stamp.dateTime=dateKey(date);
    entry.append(stamp);
    if(item.name)entry.append(el("span",item.name));
    entry.append(el("em",item.body));
    entry.onclick=()=>openEditor("notes",item);
    notes.append(entry);
  }
  renderCalendar();
}
function renderTodos(){
  const list=$("tasks");list.replaceChildren();
  for(const key of Object.keys(days).sort()){
    const tasks=days[key].tasks;
    if(!tasks.length)continue;
    list.append(el("h3",key,"todo-day"));
    for(const item of tasks){
      const row=el("div",undefined,"item");
      const check=el("input");check.type="checkbox";check.checked=item.done;
      check.setAttribute("aria-label","完成 "+item.name);
      row.classList.toggle("done",item.done);
      check.onchange=async()=>{
        const done=check.checked;
        check.disabled=true;
        if(!await persist(data=>{data[key].tasks.find(t=>t.id===item.id).done=done;})){
          check.checked=item.done;check.disabled=false;
        }
      };
      const entry=el("button",undefined,"entry");
      if(item.slot)entry.append(el("small",item.slot));
      entry.append(el("span",item.name));
      entry.onclick=()=>openEditor("tasks",item,key);
      row.append(check,entry);list.append(row);
    }
  }
  if(!list.childElementCount)list.append(el("p","暂无待办","empty"));
}
async function persist(change){
  if(!ready||busy)return false;
  busy=true;
  try{
    const draft=JSON.parse(JSON.stringify(days));change(draft);
    const response=await fetch("/api/journal",{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({revision,days:draft})});
    if(response.status===409){await loadDays();render();$("status").textContent="记录已更新，请核对后重试";return false;}
    if(!response.ok)throw Error("保存失败");
    const saved=await response.json();revision=saved.revision;
    days=saved.days;indexHistory();render();$("status").textContent="";return true;
  }catch{$("status").textContent="保存失败，请重试";return false;}
  finally{busy=false;updateCapture();window.journalAI?.syncChecks();}
}
function openEditor(kind,item,key=dateKey(date)){
  if(!ready||busy)return;
  edit={kind,id:item?.id,key,original:JSON.stringify(item)};
  $("formTitle").textContent=(item?"编辑":"添加")+types[kind];
  $("titleLabel").textContent={tasks:"事项",notes:"标题（选填）"}[kind];
  $("taskDateLabel").hidden=kind!=="tasks";$("taskDate").required=kind==="tasks";$("taskDate").value=key;
  $("detailLabel").hidden=kind==="tasks";$("remove").hidden=!item;
  $("bodyLabel").textContent="正文";
  $("name").value=item?.name||"";$("body").value=item?.body||"";
  $("name").required=kind!=="notes";$("body").required=kind==="notes";
  $("editor").showModal();(kind==="notes"?$("body"):$("name")).focus();
}
function updateCapture() {
  window.journalAI?.updateControls();
}
$("thought").oninput = () => {
  const key = dateKey(date);
  if ($("thought").value) drafts.set(key, $("thought").value);
  else drafts.delete(key);
  updateCapture();
};
$("thought").onkeydown = event => {
  if(event.key==="Enter" && !event.shiftKey && !event.isComposing){
    event.preventDefault(); if(!window.journalAI?.active())$("capture").requestSubmit();return;
  }
};
$("capture").onsubmit = event => {
  event.preventDefault();
  window.journalAI?.submit();
};

function indexHistory() {
  historyIndex = [];
  for (const key of Object.keys(days).sort().reverse()) {
    for (const kind of Object.keys(types)) {
      for (const item of [...(days[key][kind] || [])].reverse()) {
        const content = [item.name, item.body].filter(Boolean).join(" ").toLowerCase();
        const tags = new Set(Array.from(content.matchAll(/(?:^|[^\p{L}\p{N}_#])#([\p{L}\p{N}_-]+)/gu), match => match[1]));
        historyIndex.push({key, kind, item, content, tags});
      }
    }
  }
}

let historyLimit = 50;
function renderHistory() {
  const query = $("query").value.trim().toLowerCase();
  const kind = $("kind").value;
  const entries = historyIndex.filter(row => (!kind || row.kind === kind) && row.content.includes(query));
  const tags = new Set(entries.flatMap(row => [...row.tags]));
  if (activeTag) tags.add(activeTag);
  $("tags").replaceChildren();
  for (const tag of tags) {
    const button = el("button", "#" + tag);
    button.setAttribute("aria-pressed", String(activeTag === tag));
    button.onclick = () => {
      activeTag = activeTag === tag ? "" : tag;
      historyLimit = 50;
      renderHistory();
    };
    $("tags").append(button);
  }
  const results = entries.filter(row => !activeTag || row.tags.has(activeTag));
  $("matches").textContent = results.length ? results.length + " 条记录" :
    historyIndex.length ? "没有匹配的记录。" : "写下第一条记录后，就能在这里回顾。";
  const timeline = $("timeline");
  timeline.replaceChildren();
  let previousKey;
  for (const {key, kind, item} of results.slice(0, historyLimit)) {
    if (previousKey !== key) {
      timeline.append(el("h2", key));
      previousKey = key;
    }
    const entry = el("button", undefined, "history-entry");
    const label = kind === "tasks" ? (item.done ? "已完成" : "待办") : types[kind];
    entry.append(el("small", label));
    if (item.name) entry.append(el("strong", item.name));
    if (item.body) entry.append(el("span", item.body));
    entry.onclick = () => openEditor(kind, item, key);
    timeline.append(entry);
  }
  if (results.length > historyLimit) {
    const more = el("button", "显示更多记录", "write");
    more.onclick = () => { historyLimit += 50; renderHistory(); };
    timeline.append(more);
  }
}
$("todoToggle").onclick=()=>{
  const open=$("todoList").hidden;
  $("todoList").hidden=!open;
  $("todoToggle").setAttribute("aria-expanded",String(open));
};

function resetResults() { historyLimit = 50; renderHistory(); }
$("query").oninput = resetResults;
$("kind").onchange = resetResults;

function editedRecordChanged() {
  const {kind, id, key, original} = edit;
  return id && JSON.stringify(days[key]?.[kind].find(item => item.id === id)) !== original;
}

$("form").onsubmit=async e=>{
  e.preventDefault();const {kind,id,key}=edit;const name=$("name").value.trim(),body=$("body").value.trim();
  const required=kind==="notes"?$("body"):$("name");if(!required.value.trim()){required.setCustomValidity("请输入内容");required.reportValidity();required.setCustomValidity("");return}
  if(editedRecordChanged()){
    $("name").setCustomValidity("原记录已更新，请重新打开后编辑");$("name").reportValidity();$("name").setCustomValidity("");return;
  }
  if(await persist(d=>{
    d[key]??=blank();const list=d[key][kind];const target=list.find(x=>x.id===id)||{id:crypto.randomUUID()};
    target.name=name;if(kind!=="tasks")target.body=body;if(kind==="tasks")target.done??=false;
    if(!id)list.push(target);
    if(kind==="tasks" && $("taskDate").value!==key){
      const newDay=$("taskDate").value;
      d[key].tasks=list.filter(t=>t.id!==target.id); d[newDay]??=blank();d[newDay].tasks.push(target);
    }
  }))$("editor").close();
};
$("remove").onclick=()=>$("confirm").showModal();$("keep").onclick=()=>$("confirm").close();
$("destroy").onclick = async () => {
  const {kind, id, key} = edit;
  const deleted = !editedRecordChanged() && await persist(draft => {
    draft[key][kind] = draft[key][kind].filter(item => item.id !== id);
  });
  if (deleted || editedRecordChanged()) {
    $("confirm").close();
    $("editor").close();
    if (!deleted) $("status").textContent = "原记录已更新，请重新打开后核对";
  }
};
$("cancel").onclick=()=>$("editor").close();
for(const btn of document.querySelectorAll("[data-view]"))btn.onclick=()=>{view=btn.dataset.view;render();closeDrawer()};
for(const btn of document.querySelectorAll("[data-add]"))btn.onclick=()=>openEditor(btn.dataset.add);
$("today").onclick=()=>pick(new Date());
for(const [id,offset] of [["prev",-1],["next",1]])$(id).onclick=()=>{month=new Date(month.getFullYear(),month.getMonth()+offset,1);renderCalendar()};
(async()=>{try{await loadDays();ready=true;render()}catch{$("status").textContent="手账读取失败，请重新打开应用"}})();
