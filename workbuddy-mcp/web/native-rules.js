(() => {
  if(window.parent!==window)window.parent.postMessage({type:'redactor-local-ready'},'*');
  const instruction = '请处理本机工作台已批准的规则方案。仅调用 document-redactor 的 redaction_rules_context，按返回的systemPrompt和prompt生成最多12处最小修改，再调用redaction_rules_submit提交JSON方案。不要读文件、使用终端、访问网页或调用其他工具。提交后停下，等待我在本机页面核对并确认应用。';
  const insert = () => {
    const drawer = document.querySelector('.redactor-drawer');
    if (!drawer || drawer.querySelector('#native-rules-instructions')) return;
    const panel = document.createElement('section');
    panel.id = 'native-rules-instructions';
    panel.style.cssText = 'padding:12px;border:1px solid #c9d5ff;border-radius:8px;margin:12px 0';
    const text = document.createElement('p');
    text.textContent = '先准备好 WorkBuddy 会话，在下方填写需求并点击生成，再回到 WorkBuddy 发送规则任务。方案返回后，本页会显示差异，等待您确认应用。规则任务等待时间为2分钟。';
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = '复制 WorkBuddy 规则任务';
    button.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(instruction);
        button.textContent = '已复制，请在 WorkBuddy 中发送';
      } catch {
        const field = document.createElement('textarea');
        field.value = instruction;
        field.readOnly = true;
        panel.append(field);
        field.select();
      }
    });
    panel.append(text, button);
    const header = drawer.querySelector('header') || drawer.firstElementChild;
    header.after(panel);
  };
  new MutationObserver(insert).observe(document.body, { childList: true, subtree: true });
  insert();
})();

// In WorkBuddy's native app panel the host supplies expand/back controls.
// Keep the released document workbench and remove only redundant framing.
(() => {
  if (window.parent === window) return;
  document.documentElement.dataset.workbuddyEmbedded = 'true';
  const style = document.createElement('style');
  style.textContent = `
    html[data-workbuddy-embedded] .redactor-header{gap:10px;padding:10px 18px;background:#fff}
    html[data-workbuddy-embedded] .redactor-header>.redactor-link{display:none}
    html[data-workbuddy-embedded] .redactor-header h2{font-size:16px;letter-spacing:-.02em}
    html[data-workbuddy-embedded] .redactor-header [role=status]{font-size:12px}
    html[data-workbuddy-embedded] .redactor-body{overflow:hidden}
    html[data-workbuddy-embedded] .redactor-body iframe{display:block}
    html[data-workbuddy-embedded] .redactor-header .redactor-btn{padding:8px 12px}
    @media(max-width:700px){html[data-workbuddy-embedded] .redactor-header{gap:8px;padding:10px 12px}html[data-workbuddy-embedded] .redactor-header .redactor-btn{padding:7px 9px}}
  `;
  document.body.append(style);
})();

// Save completed exports to the private local export directory; never send bytes to the host/model.
(() => {
  const attach=iframe=>{
    if(iframe.dataset.redactorDownloadHook)return;iframe.dataset.redactorDownloadHook='1';
    const loaded=()=>{try{
      const child=iframe.contentWindow,doc=child.document;
      if(child.location.origin!==location.origin||doc.documentElement.dataset.redactorDownloadHook)return;
      doc.documentElement.dataset.redactorDownloadHook='1';
      doc.addEventListener('click',async event=>{
        const anchor=event.target.closest?.('a');if(!anchor||event.defaultPrevented||window.parent===window)return;
        const target=new URL(anchor.href,location.href),match=target.pathname.match(/^\/(?:history\/)?download\/([a-f0-9]{12})\/(.+)$/);
        if(target.origin!==location.origin||!match)return;
        const name=decodeURIComponent(match[2]);if(!/\.(docx|pdf|txt|md|xlsx|json)$/i.test(name)||/[\\/\r\n]/.test(name))return;
        event.preventDefault();
        let notice=doc.getElementById('redactor-native-save');
        if(!notice){
          notice=doc.createElement('div');notice.id='redactor-native-save';
          notice.setAttribute('role','status');notice.setAttribute('aria-live','polite');
          notice.style.cssText='position:static;margin:12px 0;padding:12px 14px;border:1px solid #c9dfd2;border-radius:10px;background:#f2faf5;color:#244b35;font:inherit;display:flex;gap:10px;align-items:center;flex-wrap:wrap;overflow-wrap:anywhere';
          const result=doc.getElementById('restore-msg')||doc.getElementById('result');
          (result?.parentElement||doc.querySelector('main')||doc.body).append(notice);
        }
        notice.replaceChildren();
        const message=doc.createElement('span');message.textContent='正在保存…';message.style.flex='1 1 220px';
        const close=doc.createElement('button');close.type='button';close.className='btn sm ghost';close.textContent='关闭';close.setAttribute('aria-label','关闭保存提示');close.addEventListener('click',()=>notice.remove());
        notice.append(message,close);
        try{
          const response=await fetch('/native-export',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({action:'save',sid:match[1],name})});if(!response.ok)throw Error();
          const result=await response.json();message.textContent='已保存：'+(result.name||name);
          const open=doc.createElement('button');open.type='button';open.className='btn sm ghost';open.textContent='打开文件';
          open.addEventListener('click',async()=>{
            open.disabled=true;
            try{const r=await fetch('/native-export',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({action:'open',alias:result.alias})});if(!r.ok)throw Error();}
            catch{message.textContent='文件已保存。当前无法打开，请重新打开工作台后重试；也可从历史记录取回。';}
            finally{open.disabled=false;}
          });notice.insertBefore(open,close);
        }catch{message.textContent='本次另存未完成，导出件仍在本机历史记录中。重新打开工作台后可继续保存。';}
      });
    }catch{}};iframe.addEventListener('load',loaded);loaded();
  };
  const scan=()=>document.querySelectorAll('iframe').forEach(attach);new MutationObserver(scan).observe(document.body,{childList:true,subtree:true});scan();
})();

// First-use preparation stays in the local workbench; this API carries no document data.
(() => {
  const notice = document.createElement('aside');
  notice.setAttribute('role', 'status');
  notice.style.cssText = 'position:fixed;left:16px;right:16px;bottom:16px;z-index:99999;padding:14px 18px;border:1px solid #5b4085;border-radius:10px;background:#fff;color:#26202e;box-shadow:0 4px 20px #0002';
  notice.hidden = true;
  const text = document.createElement('span');
  const retry = document.createElement('button');
  retry.type = 'button'; retry.textContent = '重试准备'; retry.hidden = true;
  retry.style.cssText = 'margin-left:16px;padding:7px 14px;cursor:pointer';
  notice.append(text, retry); document.body.append(notice);
  const labels = { checking: '正在检查运行环境…', waiting: '正在等待运行环境准备…',
    downloading: '首次使用，正在下载基础环境…', extracting: '正在展开基础环境…',
    validating: '正在检查基础环境…', dependencies: '正在准备文书处理组件…' };
  let pending = false;
  const refresh = async () => {
    if (pending || document.hidden) return;
    pending = true;
    try {
      const response = await fetch('/setup-status');
      if (!response.ok) return;
      const { stage, setup } = await response.json();
      retry.hidden = stage !== 'error';
      notice.hidden = !['preparing', 'starting', 'error'].includes(stage);
      if (stage === 'error') {
        text.textContent = setup?.code === 'UNSUPPORTED_PLATFORM' ? '此设备暂不支持自动准备运行环境。' :
          setup?.code?.includes('CHECKSUM') || setup?.code === 'UNSAFE_PYTHON_ARCHIVE' ?
            '下载文件校验未通过，已停止使用。请重试；再次失败时联系支持。' :
            '运行环境准备未完成。请检查网络后重试；文书和已保存项目仍保留在本机。';
        retry.hidden = setup?.code === 'UNSUPPORTED_PLATFORM';
      } else {
        text.textContent = stage === 'starting' ? '环境已就绪，正在打开工作台…' : (labels[setup?.phase] || '正在准备运行环境…');
        if (setup?.phase === 'downloading' && setup.total > 0)
          text.textContent += ` ${Math.floor(setup.received * 100 / setup.total)}%`;
      }
    } catch { /* Existing workbench handles connectivity recovery. */ }
    finally { pending = false; }
  };
  retry.addEventListener('click', async () => {
    retry.disabled = true;
    try { await fetch('/setup-retry', { method: 'POST' }); await refresh(); }
    finally { retry.disabled = false; }
  });
  setInterval(refresh, 2000); refresh();
})();
