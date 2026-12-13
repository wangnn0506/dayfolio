// Excerpts are stored locally. Only following the source link needs a network connection.
(() => {
  const quotes = [
    ["世事洞明皆学问，人情练达即文章。", "曹雪芹《红楼梦》第五回", "紅樓夢/第005回"],
    ["长风破浪会有时，直挂云帆济沧海。", "李白《行路难》其一", "行路難_(李白)"],
    ["锲而不舍，金石可镂。", "荀子《劝学》", "荀子/勸學篇"],
    ["莫听穿林打叶声，何妨吟啸且徐行。", "苏轼《定风波》", "定風波_(莫聽穿林打葉聲)"],
    ["沉舟侧畔千帆过，病树前头万木春。", "刘禹锡《酬乐天扬州初逢席上见赠》", "酬樂天揚州初逢席上見贈"],
    ["不以物喜，不以己悲。", "范仲淹《岳阳楼记》", "岳陽樓記"],
  ];
  const key = "dayfolio-daily-quote";
  const dayFormat = new Intl.DateTimeFormat("sv-SE", {timeZone:"Asia/Shanghai"});
  let timer;
  let lastDay;
  function refresh(){
    const now = new Date();
    const today = dayFormat.format(now);
    let saved;
    try { saved = JSON.parse(localStorage.getItem(key)); } catch { /* Invalid cache */ }
    if(saved?.day !== today || !Number.isInteger(saved.index) || !quotes[saved.index]){
      const choices = quotes.map((_,i)=>i).filter(i=>i!==saved?.index);
      saved = {day:today, index:choices[Math.floor(Math.random()*choices.length)]};
      localStorage.setItem(key,JSON.stringify(saved));
    }
    const [text,source,path] = quotes[saved.index];
    $("quoteText").textContent=text;
    $("quoteSource").textContent=source;
    $("quoteSource").href="https://zh.wikisource.org/wiki/"+path;
    if(lastDay && today!==lastDay && dateKey(date)===lastDay){
      date=new Date(today+"T12:00:00");
      month=new Date(date.getFullYear(),date.getMonth(),1);
      render();
    }
    lastDay=today;
    clearTimeout(timer);
    const midnight = Date.parse(today+"T00:00:00+08:00")+86400000;
    timer=setTimeout(refresh,Math.max(1,midnight-now.getTime()));
  }
  refresh();
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh();});
})();
