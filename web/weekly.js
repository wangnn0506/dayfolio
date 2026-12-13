// The server owns the first-use date, week boundaries and delivered reports.
(() => {
  let range, selected, request;
  const reviewButton=document.querySelector('[data-view="history"]');
  function badge(unread){
    $("reportBadge").hidden=$("openReport").hidden=!unread;
  }
  function controls(){
    $("prevWeek").disabled=!range || range.start<=range.first;
    $("nextWeek").disabled=!range || range.end>=range.today;
    $("generateWeek").hidden=!!range?.report;
    $("generateWeek").disabled=!range || !!request;
  }
  function show(result){
    $("weekResult").textContent=result.summary;
    $("weekSources").replaceChildren();
    for(const source of result.sources){
      const link=el("button",source.day+" · "+source.label);
      link.onclick=()=>window.journalAI.openRecord(source.ref).catch(e=>{$("status").textContent=e.message});
      $("weekSources").append(link);
    }
  }
  async function refresh(day, reset=false){
    if(request && !reset)return;
    request?.abort();
    const current=new AbortController();request=current;
    if(reset){range=null;show({summary:"",sources:[]});}
    controls();
    try{
      const url="/api/weekly-review"+(day?"?day="+day:"");
      const response=await fetch(url,{signal:current.signal,cache:"no-store"});
      if(!response.ok)throw Error("读取周报失败，请重试");
      const result=await response.json();
      if(current!==request)return;
      badge(result.unread);
      if(view!=="history")return;
      range=result;selected=result.start;
      $("weekRange").textContent=result.start+" 至 "+result.end;
      if(result.report){
        show(result.report);
        if(result.report.seen)return;
        const ack=await fetch("/api/weekly-reports/"+result.end+"/seen",{method:"POST",signal:current.signal});
        if(ack.ok && current===request && result.unread===result.end)badge(false);
      }
    }catch(e){if(current===request && view==="history")$("weekResult").textContent=e.message;}
    finally{if(current===request){request=null;controls();}}
  }
  $("openReport").onclick=()=>reviewButton.click();
  reviewButton.addEventListener("click",()=>{
    selected=$("reportBadge").hidden?dateKey(date):null;
    refresh(selected,true);
  });
  for(const [id,days,edge] of [["prevWeek",-1,"start"],["nextWeek",1,"end"]]){
    $(id).onclick=()=>{
      const next=new Date(range[edge]+"T12:00:00");
      next.setDate(next.getDate()+days);
      selected=dateKey(next);refresh(selected,true);
    };
  }
  $("generateWeek").onclick=async()=>{
    if(request || !range)return;
    const current=new AbortController();request=current;controls();
    show({summary:"正在生成周总结…",sources:[]});
    try{
      const response=await fetch("/api/weekly-review?day="+range.start,{method:"POST",signal:current.signal});
      const result=await response.json();
      if(!response.ok)throw Error(result.detail || "生成失败，请重试");
      if(current===request)show(result);
    }catch(e){if(current===request)$("weekResult").textContent=e.message;}
    finally{if(current===request){request=null;controls();}}
  };
  function poll(){if(!document.hidden)refresh(view==="history"?selected:null);}
  poll();
  setInterval(poll,60000);
  document.addEventListener("visibilitychange",poll);
})();
