// Formal shared UI: both surfaces use the same local service and data directory.
(() => {
  const bar=document.createElement('div');
  bar.id='redactor-location';
  bar.style.cssText='display:flex;gap:12px;align-items:center;justify-content:space-between;padding:8px 14px;background:#f7f5fb;border-bottom:1px solid #ded8e8;font:14px -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;color:#4c356f;flex:none;flex-wrap:wrap';
  const status=document.createElement('span');status.textContent='文书在本机处理';bar.append(status);
  if(!document.cookie.split(';').some(x=>x.trim()==='redactor_surface=web')) {
    const button=document.createElement('button');button.textContent='在浏览器中继续';
    button.style.cssText='font:inherit;min-height:34px;background:#fff;border:1px solid #b8aaca;border-radius:6px;color:#4c356f;padding:5px 12px;cursor:pointer';
    button.addEventListener('click',async()=>{
      button.disabled=true;
      try {
        const r=await fetch('/continue-in-browser',{method:'POST'});
        if(!r.ok)throw Error();
        status.textContent='已在浏览器打开同一工作台，文书和历史保留。';
      }catch{status.textContent='暂未打开浏览器，请稍后重试。';}
      finally{button.disabled=false;}
    });bar.append(button);
  }
  document.body.style.display='flex';document.body.style.flexDirection='column';
  const root=document.getElementById('root');root.style.height='auto';root.style.minHeight='0';root.style.flex='1';
  document.body.prepend(bar);
})();
