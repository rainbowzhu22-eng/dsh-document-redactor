// Local UI shared by DSH and MCP hosts. No document text travels through this bridge.
window.installRedactorNativeSave = invoke => {
  if(window.redactorNativeSave)return;
  const child=window,doc=document;
      const changed=()=>child.dispatchEvent(new child.Event('redactor-native-save-ready'));
      let choosing=null;
      const choose=()=>{
        if(choosing)return choosing;
        choosing=(async()=>{
          const original=await invoke({action:'directory-status'});
          return new Promise(resolve=>{
            const panel=doc.createElement('section');panel.id='redactor-directory-picker';panel.setAttribute('aria-label','保存文件夹选择器');
            panel.style.cssText='margin:10px 0;padding:14px;border:1px solid #b8aaca;border-radius:8px;background:#f7f5fb;display:flex;gap:10px;flex-wrap:wrap';
            const heading=doc.createElement('strong');heading.textContent='选择保存文件夹';heading.style.cssText='flex:1 1 100%';
            const shortcuts=doc.createElement('div');shortcuts.style.cssText='display:flex;gap:8px;flex-wrap:wrap;flex:1 1 100%';
            const path=doc.createElement('div');path.style.cssText='flex:1 1 100%;overflow-wrap:anywhere';
            const folders=doc.createElement('div');folders.setAttribute('aria-label','子文件夹');folders.style.cssText='flex:1 1 100%;display:grid;grid-template-columns:repeat(auto-fit,minmax(min(220px,100%),1fr));gap:6px;max-height:240px;overflow:auto';
            const status=doc.createElement('div');status.setAttribute('role','status');status.style.cssText='flex:1 1 100%;overflow-wrap:anywhere';
            let view=null,closed=false,saving=false,navigation=0;
            const finish=result=>{if(closed)return;closed=true;panel.remove();resolve(result);};
            const cancel=button('取消选择',()=>finish({...original,cancelled:true}));
            const select=button('选择当前文件夹',()=>commit(view.path));select.className='btn sm primary';select.disabled=true;
            const up=button('上一级',()=>{if(view?.parent)return load(view.parent);});up.disabled=true;
            const pages=doc.createElement('span');pages.style.cssText='display:flex;gap:8px;align-items:center;flex-wrap:wrap';pages.hidden=true;
            const previous=button('上一页文件夹',()=>load(view.path,Math.max(0,view.offset-100)));
            const next=button('下一页文件夹',()=>load(view.path,view.next_offset));
            pages.append(previous,next);
            const manual=doc.createElement('details');manual.style.cssText='flex:1 1 100%';
            const summary=doc.createElement('summary');summary.textContent='手动输入路径（可选）';
            const label=doc.createElement('label');label.htmlFor='redactor-directory-path';label.textContent='保存文件夹完整路径';label.style.cssText='display:block;margin-top:10px';
            const input=doc.createElement('input');input.id='redactor-directory-path';input.type='text';input.maxLength=2048;input.placeholder='已有文件夹的完整路径';input.style.cssText='width:100%;box-sizing:border-box;padding:8px;margin:8px 0';
            const apply=button('使用输入的路径',()=>commit(input.value));
            manual.append(summary,label,input,apply);
            const restoreControls=()=>{
              panel.querySelectorAll('button,input,select').forEach(control=>control.disabled=false);
              select.disabled=!view?.writable;up.disabled=!view?.parent;
              previous.disabled=!view||view.offset===0;next.disabled=!view||view.next_offset===null;
            };
            const commit=async target=>{
              if(saving||closed)return;saving=true;panel.querySelectorAll('button,input,select').forEach(control=>control.disabled=true);
              try{finish(await invoke({action:'set-directory',directory:target}));}
              catch{status.textContent='无法选择此文件夹。请选择已有、可写入的文件夹；原保存位置仍有效。';}
              finally{saving=false;if(!closed)restoreControls();}
            };
            const load=async(target,offset=0)=>{
              const request=++navigation;select.disabled=true;up.disabled=true;status.textContent='正在读取文件夹…';
              try{
                const command={action:'list-directories'};if(target!==undefined)command.directory=target;if(offset)command.offset=offset;
                const data=await invoke(command);if(closed||request!==navigation)return;view=data;
                path.textContent='当前文件夹：'+data.path;
                if(doc.activeElement!==input)input.value=data.path;
                shortcuts.replaceChildren(...data.shortcuts.map(item=>button(item.label,()=>load(item.path))));
                if(data.drives.length){
                  const drives=doc.createElement('select');drives.setAttribute('aria-label','选择磁盘');
                  const placeholder=doc.createElement('option');placeholder.value='';placeholder.textContent='选择磁盘';drives.append(placeholder);
                  data.drives.forEach(root=>{const option=doc.createElement('option');option.value=root;option.textContent=root;drives.append(option);});
                  drives.addEventListener('change',()=>{if(drives.value)load(drives.value);});shortcuts.append(drives);
                }
                folders.replaceChildren(...data.entries.map(entry=>{
                  const folder=button('📁 '+entry.name,()=>load(entry.path));folder.setAttribute('aria-label','进入文件夹 '+entry.name);folder.style.cssText='text-align:left;overflow-wrap:anywhere;white-space:normal';return folder;
                }));
                if(!data.entries.length&&!data.unavailable){const empty=doc.createElement('span');empty.textContent='本文件夹下没有可显示的子文件夹。';folders.append(empty);}
                pages.hidden=data.offset===0&&data.next_offset===null;pages.style.display=pages.hidden?'none':'flex';
                status.textContent=data.unavailable?'无法读取此文件夹。请返回上一级或选择其他位置；原保存位置仍有效。':
                  (data.fallback?'原位置暂时无法读取，已打开可浏览的位置。':'')+
                  (data.writable?'浏览不会更改保存位置；点击“选择当前文件夹”后生效。':'此文件夹不可写入，请继续浏览其他位置。');
                restoreControls();
              }catch{if(!closed&&request===navigation){status.textContent='无法打开此文件夹。可返回上一级或选择其他位置；原保存位置仍有效。';restoreControls();}}
            };
            input.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();commit(input.value);}});
            panel.addEventListener('keydown',event=>{if(event.key==='Escape'&&!saving){event.preventDefault();finish({...original,cancelled:true});}});
            panel.append(heading,shortcuts,up,path,folders,pages,select,cancel,manual,status);
            const location=doc.getElementById('dirState');if(location?.parentElement)location.parentElement.after(panel);else (doc.querySelector('main')||doc.body).append(panel);
            cancel.focus();load();
          });
        })().finally(()=>{choosing=null;});return choosing;
      };
      const button=(name,action)=>{
        const control=doc.createElement('button');control.type='button';control.className='btn sm ghost';control.textContent=name;
        control.addEventListener('click',async()=>{control.disabled=true;try{await action();}finally{control.disabled=false;}});return control;
      };
      const save=async href=>{
        const target=new URL(href,location.href),match=target.pathname.match(/^\/(?:history\/)?download\/([a-f0-9]{12})\/(.+)$/);
        if(target.origin!==location.origin||!match)throw Error('INVALID_EXPORT');
        const name=decodeURIComponent(match[2]);if(!/\.(docx|pdf|txt|md|xlsx|json)$/i.test(name)||/[\\/\r\n\x00]/.test(name))throw Error('INVALID_EXPORT');
        let notice=doc.getElementById('redactor-native-save');
        if(!notice){
          notice=doc.createElement('div');notice.id='redactor-native-save';notice.setAttribute('role','status');notice.setAttribute('aria-live','polite');
          notice.style.cssText='position:static;margin:12px 0;padding:12px 14px;border:1px solid #c9dfd2;border-radius:10px;background:#f2faf5;color:#244b35;font:inherit;display:flex;gap:10px;align-items:center;flex-wrap:wrap;overflow-wrap:anywhere';
          const result=doc.getElementById('restore-msg')||doc.getElementById('result');(result?.parentElement||doc.querySelector('main')||doc.body).append(notice);
        }
        notice.replaceChildren();
        const message=doc.createElement('span');message.textContent='正在保存…';message.style.flex='1 1 220px';notice.append(message);
        const close=button('关闭',()=>notice.remove());close.setAttribute('aria-label','关闭保存提示');
        try{
          const result=await invoke({action:'save',sid:match[1],name});message.textContent='已保存：'+(result.name||name);
          const path=doc.createElement('span');path.textContent='保存位置：'+result.folder;path.style.cssText='flex:1 1 100%;overflow-wrap:anywhere';notice.append(path);
          notice.append(button('打开文件',async()=>{try{await invoke({action:'open',alias:result.alias});}catch{message.textContent='文件已保存。当前无法打开，请从保存位置或历史记录取回。';}}));
          notice.append(button('打开保存位置',async()=>{try{await invoke({action:'reveal',alias:result.alias});}catch{message.textContent='文件已保存。当前无法打开文件夹，请按上方保存位置查找。';}}));
          notice.append(button('更改后续保存位置',async()=>{try{const selected=await choose();if(!selected.cancelled)changed();message.textContent=(selected.cancelled?'已取消选择，后续继续保存到：':'后续将保存到：')+selected.path;}catch{message.textContent='未能选择文件夹，原保存位置仍有效。请重试。';}}));
          notice.append(close);return result;
        }catch(error){message.textContent='本次另存未完成，导出件仍在本机历史记录中。请重新选择有写入权限的文件夹后重试。';notice.append(close);error.exportDetails={stage:'保存已生成的文件',error:message.textContent,advice:'重试选择文件夹，或从历史记录继续另存。'};throw error;}
      };
      child.redactorNativeSave={status:()=>invoke({action:'directory-status'}),choose,
        reset:async()=>{const result=await invoke({action:'reset-directory'});changed();return result;},save};
      changed();
      doc.addEventListener('click',async event=>{
        const anchor=event.target.closest?.('a');if(!anchor||event.defaultPrevented)return;
        const target=new URL(anchor.href,location.href);
        if(target.origin!==location.origin||!/^\/(?:history\/)?download\/[a-f0-9]{12}\//.test(target.pathname))return;
        event.preventDefault();try{await save(anchor.href);}catch{/* The visible save notice retains the recovery action. */}
      });
  if(!doc.getElementById('dirState') && (/^\/(?:pdf|xlsx)\//.test(location.pathname) || doc.querySelector('a[href*="/download/"]') || doc.getElementById('restore-msg'))){
    const bar=doc.createElement('section');bar.className='toolbar';bar.setAttribute('aria-label','保存位置');
    const folder=button('选择保存文件夹…',async()=>{try{const result=await choose();await update(result);}catch{label.textContent='未能选择文件夹，原保存位置仍有效。';}});
    const reset=button('恢复默认位置',async()=>{try{await invoke({action:'reset-directory'});await update();}catch{label.textContent='未能恢复默认位置，请重试。';}});
    const label=doc.createElement('span');label.id='dirState';label.style.overflowWrap='anywhere';
    const update=async info=>{info=info||await invoke({action:'directory-status'});label.textContent=(info.cancelled?'已取消选择，继续使用':'')+(info.selected?'保存文件夹：':'默认保存位置：')+info.path;reset.hidden=!info.selected;folder.textContent=info.selected?'更换保存文件夹…':'选择保存文件夹…';};
    bar.append(folder,reset,label);
    const exporter=doc.getElementById('export');if(exporter?.parentElement)exporter.parentElement.after(bar);else (doc.querySelector('main')||doc.body).prepend(bar);
    void update().catch(()=>{label.textContent='暂时无法读取保存位置，请重试选择。';});
  }
};

// DSH uses its authenticated host RPC. A per-runtime capability binds the reply to this frame.
(() => {
  const channel='__REDACTOR_NATIVE_CHANNEL__';
  if(!/^[a-f0-9]{64}$/.test(channel)||window.parent===window)return;
  const pending=new Map();let parentOrigin=null,connected=false;
  const invoke=command=>new Promise((resolve,reject)=>{
    const id=crypto.randomUUID();
    const timer=setTimeout(()=>{pending.delete(id);reject(Error('NATIVE_SAVE_TIMEOUT'));},15000);
    pending.set(id,{resolve,reject,timer});
    window.parent.postMessage({type:'dsh-redactor:native-request',channel,id,command},parentOrigin);
  });
  window.addEventListener('message',event=>{
    if(event.source!==window.parent||event.data?.channel!==channel)return;
    const data=event.data;
    if(data.type==='dsh-redactor:native-ready'&&!connected){connected=true;parentOrigin=event.origin;window.installRedactorNativeSave(invoke);}
    if(data.type==='dsh-redactor:native-response'&&event.origin===parentOrigin&&pending.has(data.id)){
      const request=pending.get(data.id);pending.delete(data.id);clearTimeout(request.timer);
      if(data.ok)request.resolve(data.value);else request.reject(Error('NATIVE_SAVE_FAILED'));
    }
  });
  window.parent.postMessage({type:'dsh-redactor:native-hello'},'*');
})();
