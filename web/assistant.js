// The assistant shares the journal's date, composer, editor and saved records.
(() => {
  const sessionKey = "daynote-session";
  const retryKey = "dayfolio-pending-request";
  let sid = "", messages = [], active = null, loading = false;
  let visibleRequest = null;
  const hint = text => { $("aiStatus").textContent = text; };

  async function api(path, method="GET", data) {
    const response=await fetch("/api/"+path,{method,cache:"no-store",
      headers:data?{"Content-Type":"application/json"}:{},body:data?JSON.stringify(data):undefined});
    if(!response.ok){
      const problem = await response.json().catch(()=>({}));
      throw Error(typeof problem.detail==="string"?problem.detail:"请求失败，请重试");
    }
    return response.json();
  }
  function updateControls(){
    const running=active || messages.at(-1)?.status==="running";
    const send=$("captureSave"),label=running?"停止":"发送";
    send.setAttribute("aria-label",label);
    send.title=label;
    send.classList.toggle("is-running",!!running);
    journalCompanion.update(!!running);
    $("captureSave").disabled=!ready || loading || !sid || (!running && !$("thought").value.trim());
    $("regen").hidden=!!running || loading || !visibleRequest || messages.at(-1)?.request!==visibleRequest;
  }
  async function openRecord(ref){
    const [,table,id]=ref.match(/^#(tasks|diaries)\/(\d+)$/);
    const rows=await api("records");
    const row=rows[table].find(r=>r.id===Number(id));
    if(!row)throw Error("原记录已不存在");
    await loadDays();
    const kind=table==="tasks"?"tasks":"notes";
    const key=row.journal_key || (kind==="tasks"?"task:":"diary:")+id;
    const item=days[row.day]?.[kind].find(r=>r.id===key);
    if(!item)throw Error("记录已变更，请重新查找");
    if(view!=="history")pick(new Date(row.day+"T12:00:00"));
    openEditor(kind,item,row.day);
  }
  function rich(node,content){
    node.replaceChildren();
    let end=0;
    for(const match of content.matchAll(/\[([^\]\n]+)\]\((#(?:tasks|diaries)\/\d+|https?:\/\/[^\s)]+)\)/g)){
      node.append(content.slice(end,match.index));
      const a=el("a",match[1]);a.href=match[2];
      if(match[2].startsWith("#"))a.onclick=e=>{e.preventDefault();openRecord(match[2]).catch(error=>hint(error.message));};
      else {a.target="_blank";a.rel="noopener noreferrer";}
      node.append(a);end=match.index+match[0].length;
    }
    node.append(content.slice(end));
  }
  function syncChecks(){
    const entries=Object.values(days).flatMap(day=>day.tasks);
    for(const box of $("aiThread").querySelectorAll("[data-saved-task]")){
      const task=entries.find(item=>item.id===box.dataset.savedTask);
      box.checked=!!task?.done; box.disabled=!task||busy;
    }
  }
  function savedPlan(node,content){
    if(!/^已保存 \d+ 项任务\n/.test(content))return false;
    const [title,...lines]=content.split("\n").filter(Boolean);
    if(!lines.length || !lines.every(line=>/\]\(#tasks\/\d+\)$/.test(line)))return false;
    node.append(el("strong",title));
    for(const line of lines){
      const row=el("div",undefined,"saved-plan-row"),text=el("span");
      const box=el("input"); box.type="checkbox";box.dataset.savedTask="task:"+line.match(/#tasks\/(\d+)\)$/)[1];
      box.setAttribute("aria-label","完成 "+line.split(" · ").pop().replace(/\[(.*)\]\(.*\)/,"$1"));
      box.onchange=async()=>{
        const next=box.checked;box.disabled=true;
        await persist(data=>{
          for(const group of Object.values(data)){
            const task=group.tasks.find(t=>t.id===box.dataset.savedTask);
            if(task){task.done=next;return;}
          }
          throw Error("任务不存在");
        });syncChecks();
      };
      rich(text,line);row.append(box,text);node.append(row);
    }
    return true;
  }
  function renderThread(){
    const thread=$("aiThread");thread.replaceChildren();
    const answer=messages.at(-1);
    if(answer?.role==="assistant" && answer.request===visibleRequest){
      const node=el("article",undefined,"ai-message assistant"), body=el("div");
      if(answer.status!=="done" || !savedPlan(body,answer.content)){
        rich(body,answer.content || (answer.status==="running"?"正在处理…":""));
      }
      node.append(body);
      if(answer.status==="stopped" || answer.status==="error"){
        node.append(el("small",answer.status==="stopped"?"已停止":"回复中断"));
      }
      thread.append(node);
    }
    thread.scrollTop=thread.scrollHeight;syncChecks();updateControls();
  }
  async function loadSession(selected=sid){
    loading=true;updateControls();
    try{
      let sessions=await api("sessions");
      if(!sessions.length){await api("sessions","POST");sessions=await api("sessions");}
      const next=sessions.some(s=>s.id===selected)?selected:sessions[0].id;
      if(next!==sid){visibleRequest=null;$("aiThread").replaceChildren();hint("");}
      sid=next;
      localStorage.setItem(sessionKey,sid);
      messages=await api("sessions/"+sid+"/messages?latest=true");
      renderThread();
    }finally{loading=false;updateControls();}
  }
  async function transmit(payload,regenerate){
    active=new AbortController();
    visibleRequest=payload.request_id;
    const originalDay=dateKey(date), raw=$("thought").value;
    if(!regenerate){drafts.delete(originalDay);$("thought").value="";messages=[{role:"user",content:payload.message}];}
    else messages.pop();
    const answer={role:"assistant",content:"",request:payload.request_id,status:"running"};
    messages.push(answer);renderThread();hint("正在生成…");
    try{
      const response=await fetch("/api/"+(regenerate?"regenerate":"chat"),{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload),signal:active.signal});
      if(!response.ok)throw Error((await response.json()).detail || "发送失败");
      const reader=response.body.getReader(),decoder=new TextDecoder();
      let buffer="";
      while(true){
        const {done,value}=await reader.read();if(done)break;
        buffer+=decoder.decode(value,{stream:true});
        let split;
        while((split=buffer.indexOf("\n\n"))>=0){
          const frame=buffer.slice(0,split);buffer=buffer.slice(split+2);
          if(!frame.startsWith("data: "))continue;
          const event=JSON.parse(frame.slice(6));
          answer.content+=event.delta || "";if(event.status)answer.status=event.status;
        }
        const thread=$("aiThread"),follow=thread.scrollHeight-thread.scrollTop-thread.clientHeight<72;
        rich(thread.lastElementChild.firstChild,answer.content || "正在处理…");
        if(follow)thread.scrollTop=thread.scrollHeight;
      }
      if(answer.status==="running")throw Error("连接中断，请重试");
      localStorage.removeItem(retryKey);
      hint(answer.status==="error"?"回复中断，可重新生成":"");
    }catch(error){
      if(error.name==="AbortError"){hint("已停止");localStorage.removeItem(retryKey);}
      else{
        hint(error.message);
        if(!regenerate && !drafts.has(originalDay))drafts.set(originalDay,raw);
      }
    }finally{
      active=null;
      try{await loadDays();render();await loadSession(payload.session_id);}
      catch(error){hint(error.message);}
      updateCapture();
    }
  }
  async function submit(){
    if(loading || !sid)return;
    const last=messages.at(-1);
    if(active || last?.status==="running"){
      await api("sessions/"+sid+"/stop/"+last.request,"POST");
      if(active)active.abort();else {await loadDays();render();await loadSession();}
      return;
    }
    const raw=$("thought").value;if(!raw.trim())return;
    const text="【手账日期 "+dateKey(date)+"】\n"+raw;
    let payload=JSON.parse(localStorage.getItem(retryKey)||"null");
    if(payload?.session_id!==sid || payload.message!==text){
      payload={session_id:sid,request_id:crypto.randomUUID(),message:text};
    }
    localStorage.setItem(retryKey,JSON.stringify(payload));
    await transmit(payload,false);
  }
  const guarded=work=>()=>Promise.resolve().then(work).catch(e=>hint(e.message));
  $("regen").onclick=guarded(async()=>{
    const answer=messages.at(-1),user=messages.at(-2);
    if(active || !user || answer.role!=="assistant")return;
    closeDrawer();
    await transmit({session_id:sid,request_id:answer.request,message:user.content},true);
  });
  window.journalAI={updateControls,syncChecks,openRecord,submit:guarded(submit),active:()=>!!active};
  loadSession(localStorage.getItem(sessionKey)).catch(e=>hint(e.message));
  if(/^#(?:tasks|diaries)\/\d+$/.test(location.hash))openRecord(location.hash).catch(e=>hint(e.message));
})();
