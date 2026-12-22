"""Single-document PDF review interface (simplified)."""
import json

from contract_ui_notices import EXPORT_FEEDBACK_JS, EXPORT_REVIEW_NOTICE, EXPORT_UNRECOGNIZED_NOTE

TYPE_DETAIL_JS = r"""
const expandedPdfTypes=new Set();
const pdfApplied=state=>['redact','redact-box','covered','manual-covered'].includes(state);
async function locateTypeCandidate(entry){
  const a=entry.item;
  if(Number.isInteger(a.page))await show(a.page);
  if(a.bbox){
    ocrSelection={page:a.page,index:-1,bbox:a.bbox};draw();
    let marker=$('ocrfocus');
    if(!marker){marker=document.createElement('div');marker.id='ocrfocus';$('source').append(marker);}
    Object.assign(marker.style,{position:'absolute',pointerEvents:'none',left:a.bbox[0]*zoom+'px',
      top:a.bbox[1]*zoom+'px',width:(a.bbox[2]-a.bbox[0])*zoom+'px',height:(a.bbox[3]-a.bbox[1])*zoom+'px'});
    marker.scrollIntoView({block:'center',inline:'nearest',behavior:'smooth'});
  }
}
function renderPdfTypeDetails(){
  if(!p)return;
  const host=$('pdfTypeDetails');if(!host)return;
  const scroll=host.scrollTop;host.replaceChildren();
  const types=new Map();
  for(const collection of ['candidates','unlocated_candidates']){
    for(const item of p[collection]||[]){
      const group=types.get(item.type)||[];
      group.push({item,collection,state:reviewState(item,collection)});types.set(item.type,group);
    }
  }
  for(const [type,entries] of types){
    const details=document.createElement('details');details.dataset.typeDetails=type;
    details.open=expandedPdfTypes.has(type);
    details.ontoggle=()=>{if(details.open)expandedPdfTypes.add(type);else expandedPdfTypes.delete(type);};
    const summary=document.createElement('summary');
    const values=new Map();for(const e of entries){const g=values.get(e.item.value)||[];g.push(e);values.set(e.item.value,g);}
    summary.textContent=entries[0].item.label+' · '+entries.length+'处 / '+values.size+'项文本 · 已选'+entries.filter(e=>pdfApplied(e.state)).length+'处';
    details.append(summary);
    const defaultLabel=document.createElement('label'),defaultCheck=document.createElement('input');defaultCheck.type='checkbox';
    defaultCheck.checked=p.type_defaults?.[type]!==false;
    defaultCheck.onchange=()=>change('type-default-toggle',{type,enabled:defaultCheck.checked});
    defaultLabel.append(defaultCheck,document.createTextNode('类型默认处理（单处选择优先）'));details.append(defaultLabel);
    for(const [value,group] of values){
      const box=document.createElement('div');box.className='item';
      const name=document.createElement('strong');name.textContent=value+' · '+group.length+'处';box.append(name);
      const manual=group.some(e=>['covered','manual-covered'].includes(e.state));
      if(group.length>1&&!manual){
        const restore=group.every(e=>!pdfApplied(e.state));
        const batch=segButton((restore?'恢复':'取消')+'本文同值 '+group.length+' 处',false,
          ()=>change('same-value-choice',{type,value,selected:restore}));
        batch.disabled=restore&&group.some(e=>e.collection!=='candidates'||!canAutoRedact(e.item));
        box.append(batch);
      }
      for(const entry of group){
        const a=entry.item,row=document.createElement('div');row.className='item';row.dataset.candidateId=a.id;
        const label=document.createElement('label'),check=document.createElement('input');check.type='checkbox';
        check.checked=pdfApplied(entry.state);
        check.disabled=entry.collection!=='candidates'||['covered','manual-covered'].includes(entry.state)||
          (!check.checked&&!canAutoRedact(a));
        check.setAttribute('aria-label','处理'+a.value+'，第'+(a.page||'未知')+'页');
        check.onchange=()=>change('candidate',{page:a.page,id:a.id,selected:check.checked});
        label.append(check,document.createTextNode('第'+(a.page||'未知')+'页 · '+stateText(entry.state)));row.append(label);
        if(entry.collection==='unlocated_candidates'&&entry.state==='pending')
          row.append(segButton('保留原文',false,()=>change('unlocated-keep',{page:a.page||cur,id:a.id})));
        const locate=segButton('定位原文',false,()=>locateTypeCandidate(entry).catch(err));
        locate.disabled=!Number.isInteger(a.page);row.append(locate);
        if(['covered','manual-covered'].includes(entry.state)){
          const note=document.createElement('small');note.textContent=' 手工遮盖请在原页单独删除';row.append(note);
        }
        box.append(row);
      }
      details.append(box);
    }
    host.append(details);
  }
  host.scrollTop=scroll;
}
"""


def page(sid):
    sid_json = json.dumps(sid)
    # 页面模板必须用 raw f-string：非 raw 时 JS 里的 \n / \t 会先被 Python 实例化，
    # 生成未闭合的 JS 字符串字面量（整段脚本 SyntaxError、页面永不刷新）。参见 H4。
    return rf'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>PDF 核对</title>
<style>
*{{box-sizing:border-box}}body{{font:15px/1.5 -apple-system,BlinkMacSystemFont,"Microsoft YaHei",sans-serif;margin:0;color:#243342;background:#f5f7fa}}
header{{background:white;border-bottom:1px solid #ddd;padding:12px 20px;display:flex;justify-content:space-between;gap:12px;align-items:center}}
button,a.button{{border:1px solid #ccd5dd;background:#fff;border-radius:7px;padding:7px 12px;cursor:pointer;color:#184d7c;text-decoration:none;font:inherit}}
button.primary{{background:#1265a8;color:white;border-color:#1265a8}}button:disabled{{opacity:.5;cursor:default}}
main{{display:grid;grid-template-columns:225px minmax(320px,1fr) minmax(320px,1fr);gap:12px;padding:12px;height:calc(100vh - 64px)}}
#previewstatus.retry{{cursor:pointer;color:#b42318;text-decoration:underline}}aside,.pane{{background:white;border:1px solid #dde3e8;border-radius:9px;overflow:auto;padding:12px}}
.pane h3{{position:sticky;top:-12px;background:white;margin:-12px -12px 12px;padding:12px;border-bottom:1px solid #ddd;z-index:2}}
.pane{{scrollbar-gutter:stable}}
.pdf-zoom{{margin-bottom:6px}}
.pdf-zoom input{{width:5.5em;font:inherit;padding:5px 6px}}
.pdf-zoom [aria-pressed="true"]{{background:#e7f2fb}}
#zoomerror{{margin:4px 0;color:#b42318}}
.sheet{{position:relative;display:block;width:max-content;transform-origin:top left;line-height:0}}
.sheet img{{max-width:none;display:block}}.sheet canvas{{position:absolute;inset:0;cursor:crosshair}}
.pagebtn{{display:flex;align-items:center;gap:8px;width:100%;text-align:left;margin:5px 0}}.pagebtn img{{width:34px;height:46px;object-fit:contain;border:1px solid #ddd;background:white}}.pagebtn.active{{background:#e7f2fb}}
.dot{{width:9px;height:9px;border-radius:50%;flex:none}}.dot.ok{{background:#0a8b5f}}.dot.warn{{background:#d98200}}.dot.busy{{background:#88939d}}
.item{{border-bottom:1px solid #e8e8e8;padding:8px 0;word-break:break-all}}.muted{{color:#617384;font-size:13px}}
.toolbar{{display:flex;gap:7px;flex-wrap:wrap;align-items:center}}#notice{{padding:8px;margin:8px 0;background:#eef6fd;border-radius:6px}}
#error{{color:#a32e2e;white-space:pre-wrap}}#work{{display:none}}
#pagewarn{{white-space:pre-wrap;color:#62430b;background:#fff6e6;border:1px solid #efd08a;border-radius:6px;padding:8px;margin:8px 0}}
#pagewarn.error{{color:#243342;background:#fff;border-color:#d8dee5}}
#pagewarn .parse-title{{font-weight:700;cursor:pointer}}
#pagewarn .parse-entry{{margin-top:5px;padding:5px 8px;border-left:3px solid #b98217;background:#fff7e6;color:#62430b}}
#pagewarn .parse-entry.error{{border-left-color:#bd3d36;background:#fff0ef;color:#812b27}}
.alert.warn{{color:#70470a;background:#fff6e6;border:1px solid #efd08a;border-radius:6px;padding:9px;margin:8px 0;font-weight:700}}
.alert.info{{color:#184d7c;background:#eef6fd;border:1px solid #b8d8f0;border-radius:6px;padding:9px;margin:8px 0}}
.notice-secondary{{display:block;color:#617384;font-size:12px;line-height:1.5;margin-top:3px}}
.seg{{display:inline-flex;border:1px solid #ccd5dd;border-radius:7px;overflow:hidden;vertical-align:middle}}
.seg button{{border:0;border-radius:0;padding:3px 9px;font-size:13px}}.seg button.on{{background:#1265a8;color:white}}
.red{{border-left:3px solid #c0392b;padding-left:8px}}
#exportstatus{{white-space:pre-wrap;margin:8px 0;color:#617384}}
#exportgate{{display:none;white-space:pre-wrap;margin:7px 0 8px;padding:8px 10px;color:#812b27;background:#fff0ef;border:1px solid #e1aaa6;border-radius:6px;font-weight:700}}
#exportconfirm{{display:none;color:#70470a;background:#fff6e6;border:1px solid #efd08a;border-radius:8px;padding:10px;margin:8px 0}}
#exportconfirm ul{{margin:6px 0 8px 18px}}
#pdfTypeDetails{{max-height:360px;overflow:auto;overflow-wrap:anywhere}}#pdfTypeDetails button{{padding:4px 7px;font-size:12px}}
#pdfTypeDetails label{{display:inline-flex;gap:5px;align-items:center;font-size:13px}}
.ocr-rows{{max-height:260px;overflow:auto;border:1px solid #dde3e8;border-radius:7px}}.ocr-row{{display:block;width:100%;text-align:left;border:0;border-bottom:1px solid #e8e8e8;border-radius:0;white-space:pre-wrap;overflow-wrap:anywhere;padding:9px}}.ocr-row small{{display:block;color:#617384;line-height:1.5}}.ocr-row[aria-pressed="true"]{{background:#e7f2fb}}
details{{margin:8px 0}}details summary{{cursor:pointer;color:#184d7c}}
@media(max-width:1100px){{main{{grid-template-columns:210px minmax(0,1fr) minmax(0,1fr)}}aside,.pane{{min-width:0}}}}
@media(max-width:960px){{header{{flex-wrap:wrap}}main{{grid-template-columns:minmax(0,1fr);height:auto}}.pane{{max-height:85vh}}}}
</style></head><body>
<header><div><a href="/">首页</a>　<strong>PDF 核对</strong>　<span id="filename"></span></div><div class="toolbar"><a class="button" href="/history">本机项目</a><button id="original">取回原始 PDF</button><button id="relink">重新关联原件</button><input id="relinkFile" type="file" accept=".pdf" hidden></div></header>
<main><aside><div id="status">正在读取项目…</div>
<div id="notice">在本机识别文字，优先替换为代号；原件不会被修改。</div>
<details id="pdfTypes"><summary>识别类型 · 展开明细</summary><p class="muted">取消仅保留对应识别项；独立的手工遮盖需在原页单独删除。</p><div id="pdfTypeDetails"></div></details>
<div id="error"></div><div id="pagewarn"></div>
<div id="pages"></div>
<h4>本页候选</h4><div id="reditems"></div><div id="items"></div>
<details><summary>高级</summary>
<div class="toolbar" style="margin:8px 0"><button id="cancel">取消识别</button><button id="retry">重试处理</button><button id="retryPage">重试本页识别</button><button id="syncCase">重新检查同案规则</button></div>
<h4>补充敏感原文</h4>
<input id="termLabel" placeholder="代号名称，如 项目名称" style="width:100%"><input id="termValues" placeholder="原文；别名以分号分隔" style="width:100%"><label><input id="termCase" type="checkbox">同案文书共用</label><button id="termAdd">查找并加入</button>
</details></aside>
<section class="pane"><h3>原页 · 点击候选切换处理；拖动框选遮盖</h3><form class="toolbar pdf-zoom" id="zoomform">
<button id="zoomout" type="button" aria-label="两栏缩小">－</button>
<label for="zoominput">两栏缩放</label><input id="zoominput" type="text" inputmode="numeric" value="100" aria-describedby="zoomhint zoomerror"><span>%</span>
<button type="submit">应用</button><button id="zoomin" type="button" aria-label="两栏放大">＋</button>
<button id="zoomreset" type="button">100%</button><button id="zoomfit" type="button" aria-pressed="false">适应宽度</button>
<button id="undo" type="button" title="撤销最近一次更改">撤销最近更改</button>
</form><div id="zoomhint" class="muted">50%–200%</div><p id="zoomerror" role="status" hidden></p>
<p class="muted">印章、签名、漏识别文字请在原页直接拖动框选；已有遮盖可移动、调整或删除。</p>
<details id="ocrpanel"><summary>逐行核对本页 OCR 文字</summary><p class="muted">包含未命中敏感规则及未纳入自动识别的行。这里的 OCR 分值表示文字识别把握程度；候选置信度用于判断敏感类型，二者不同。识别结果不能替代原页通读，漏项请手工框选。</p><p id="ocrstatus" class="muted" role="status"></p><label><input id="ocrchecked" type="checkbox">我已人工核对本页 OCR 文字</label><div id="ocrlines" class="ocr-rows"></div></details>
<label id="imageReview" hidden><input id="imageReviewed" type="checkbox">我已检查本页印章、照片和签名，并补框遮盖或确认保留</label>
<div id="source" class="sheet"><img alt="原页"><canvas></canvas></div></section>
<section class="pane"><h3>导出预览</h3><p class="muted" id="previewstatus" hidden></p>
<div id="preview" class="sheet"><img alt="预览页"></div>
<p class="alert info" id="exportdisclaimer"><span>{EXPORT_REVIEW_NOTICE}<small class="notice-secondary">{EXPORT_UNRECOGNIZED_NOTE}</small></span></p>
<div class="toolbar" style="margin-top:14px"><button id="prev">上一页</button><button id="next">下一页</button><button class="primary" id="export">导出脱敏 PDF</button></div>
<div id="exportgate" role="alert"></div>
<p id="exportstatus"></p>
<p id="exportnotes" class="muted" style="white-space:pre-wrap"></p>
<div id="exportconfirm"></div>
<details><summary>导出说明</summary><p class="muted">代号覆盖原文字像素，短框依次使用短中文类型或字母加编号（如机构O1、姓名P1）。PDF导出将每页转换为图片，不保留文本层，不生成映射文件，无法用工具还原；可点击链接会被移除。批注及批注人名称可能保留，请逐页核对。检测到的未处理项必须处理或明确保留后才能导出；未识别内容仍按原文保留。</p></details>
</section></main>
<script>
{EXPORT_FEEDBACK_JS}
{TYPE_DETAIL_JS}
const sid={sid_json};let p=null,cur=1,zoom=1,imgUrl='',previewUrl='',drag=null,drawMode='',activeRegion=null,renderId=0,ocrRequestId=0,ocrSelection=null,thumbTasks={{}},warnOpen=false;
const $=id=>document.getElementById(id);
const MIN_ZOOM_PERCENT=50,MAX_ZOOM_PERCENT=200,ZOOM_STEP=25;
const sheets=['source','preview'].map(id=>{{
    const element=$(id);
    return {{element,pane:element.closest('.pane'),image:element.querySelector('img'),
        canvas:element.querySelector('canvas'),page:null}};
}});
let fitWidth=false,scrollLeader=sheets[0];
const mirroredScroll=new WeakMap();
const candidateBoxes=a=>Array.isArray(a.bboxes)&&a.bboxes.length?a.bboxes:[a.bbox];
async function api(path,body){{const r=await fetch(path,{{method:body?'POST':'GET',headers:{{'Content-Type':'application/json','X-Local-Project':'1'}},body:body?JSON.stringify(body):undefined}});const j=await r.json();if(!r.ok||j.ok===false){{let e=Error(j.error||'操作失败');e.code=j.code||'';throw e}}return j;}}
function err(e){{let message=String(e.message||e);if(/Failed to fetch|NetworkError|Load failed/i.test(message))message='本地脱敏服务连接中断。请重新运行工具；启动工具后如果出现黑色窗口，请保持开启；关闭后将无法正常使用。';$('error').textContent=message}}
function clearExportGate(){{let el=$('exportgate');el.textContent='';el.style.display='none';el.dataset.reviewGate='';}}
function showExportGate(details){{
    const el=$('exportgate');
    showExportProblem(el,details);
    el.style.display='block';
    el.dataset.reviewGate=details.code==='PDF_DISPOSITION_REQUIRED'?'1':'';
    const pageNumber=details.location?.pages?.[0];
    if(pageNumber){{
        const go=document.createElement('button');
        go.textContent='前往第 '+pageNumber+' 页';
        go.onclick=()=>show(pageNumber);
        el.append(go);
    }}else if(details.code==='PDF_ORIGINAL_UNAVAILABLE'){{
        const relink=document.createElement('button');
        relink.textContent='重新关联原件';
        relink.onclick=()=>$('relinkFile').click();
        el.append(relink);
    }}
}}
function syncExportGate(){{
    if($('exportgate').dataset.reviewGate!=='1')return;
    const issue=p?.review_evaluation?.hard_issues?.[0];
    if(!issue){{clearExportGate();return}}
    showExportGate({{stage:'检查 PDF 复核状态',code:'PDF_DISPOSITION_REQUIRED',
        error:issue.action,advice:'前往相关页面按提示处理，再重新导出。',location:{{pages:issue.pages||[]}}}});
}}
function setProject(next){{p=next;inspectedUnlocatedId=null;$('error').textContent='';updateWarn();syncExportGate();renderPdfTypeDetails();}}
function reviewEntry(a,collection='candidates'){{return (p.review_evaluation?.states||[]).find(s=>s.candidate_ref.collection===collection&&s.candidate_ref.id===a.id)}}
function reviewState(a,collection='candidates'){{return reviewEntry(a,collection)?.state||'pending'}}
function canAutoRedact(a){{return reviewEntry(a)?.can_auto_redact===true}}
function stateText(st){{return ({{'redact':'已替换','redact-box':'已按框替换','covered':'已遮盖','manual-covered':'已遮盖','keep':'手动保留','policy-excluded':'旧策略保留','type-default-keep':'按类型明确保留','optional':'尚未处理','pending':'待人工处理'}})[st]||st}}
async function refresh(){{try{{let j=await api('/api/pdf/status/'+sid);setProject(j.project);$('filename').textContent=p.filename;const done=p.pages.filter(x=>x.reviewed).length;
$('status').textContent=`${{p.stage==='processing'?'扫描中，请耐心等待':p.stage==='review'?((p.review_evaluation?.pending_occurrences||0)?'扫描完成，请先处理待确认项':'扫描完成，可导出'):p.stage==='exported'?'已导出':p.stage}} · 已处理 ${{p.done}}/${{p.pages.length}} 页`;
renderList();$('cancel').style.display=p.stage==='processing'?'':'none';$('retry').style.display=['failed','cancelled'].includes(p.stage)?'':'none';$('syncCase').style.display=p.case_rules_pending?'':'none';
if(p.stage==='processing'){{setTimeout(refresh,850);return}}
if(p.stage==='failed'||p.stage==='cancelled'){{renderPolicy();await show(cur);return}}
await show(cur);renderPolicy();}}catch(e){{err(e)}}}}
function renderPolicy(){{if(!p)return;let box=$('notice');box.replaceChildren();let intro=document.createElement('div');intro.textContent='在本机识别文字，优先替换为代号；原件不会被修改。当前策略：'+(p.policy_id==='preserve_transaction'?'保留金额、日期':'隐藏金额、日期')+'。默认未勾选的候选仍须处理或明确保留。';box.append(intro);if(p.link_annotation_status==='unknown'||p.text_parse_fallback){{let compatibility=document.createElement('p');compatibility.className='alert warn';compatibility.textContent='原件部分结构无法解析，已使用可用的页面图像继续处理；链接数量可能未知，请逐页核对。导出仍进行像素重建与链接检查。';box.append(compatibility)}}let regionCount=(p.regions||[]).length;if(regionCount){{let warn=document.createElement('div');warn.className='alert warn';warn.textContent='当前有 '+regionCount+' 处手工遮盖区域。手工遮盖会保留并在导出摘要中列明。';box.append(warn)}}}}
function pageDot(x){{if(x.stage!=='ready')return 'busy';if(x.ocr==='failed'||x.ocr==='empty'||x.ocr_supplement==='failed'||x.ocr_supplement==='empty')return 'warn';let stats=x.ocr_line_stats||{{}};if(Object.values(stats).some(v=>v>0)||x.dropped_lines>0)return 'warn';return 'ok'}}
function renderList(){{$('pages').replaceChildren();p.pages.forEach(x=>{{let b=document.createElement('button');b.className='pagebtn'+(x.page===cur?' active':'');if(x.stage==='ready'){{let im=document.createElement('img');im.alt='第 '+x.page+' 页缩略图';b.append(im);if(!thumbTasks[x.page])thumbTasks[x.page]=fetch('/api/pdf/thumb/'+sid+'/'+x.page,{{headers:{{'X-Local-Project':'1'}}}}).then(r=>{{if(!r.ok)throw Error('缩略图失败');return r.blob()}}).then(blob=>URL.createObjectURL(blob)).catch(()=>{{delete thumbTasks[x.page];return null}});thumbTasks[x.page].then(url=>{{if(url&&im.isConnected)im.src=url}})}}
let dot=document.createElement('span');dot.className='dot '+pageDot(x);b.append(dot,document.createTextNode(`第 ${{x.page}} 页${{x.ocr==='failed'?' · 识别失败':x.ocr==='empty'?' · 未识别文字':''}}`));b.onclick=()=>show(x.page);$('pages').append(b)}})}}
async function show(n){{if(!p||n<1||n>p.pages.length)return;if(n!==cur){{warnOpen=false;ocrSelection=null;drag=null;$('ocrfocus')?.remove()}}cur=n;renderList();updateWarn();loadOcrLines();let x=p.pages[n-1],id=++renderId;if(x.stage!=='ready')return;const pageReq=fetch('/api/pdf/page/'+sid+'/'+n,{{headers:{{'X-Local-Project':'1'}}}}),previewReq=fetch('/api/pdf/preview/'+sid+'/'+n,{{headers:{{'X-Local-Project':'1'}}}});previewStatus('导出预览生成中…',false);try{{let r=await pageReq;if(!r.ok)throw Error('页面图像尚未准备');let a=URL.createObjectURL(await r.blob());if(id!==renderId){{URL.revokeObjectURL(a);return}}
if(imgUrl)URL.revokeObjectURL(imgUrl);imgUrl=a;setSheet('source',a,x);updateWarn();draw();}}catch(e){{err(e);return}}
try{{let s=await previewReq;if(!s.ok)throw Error('预览尚未生成');let b=URL.createObjectURL(await s.blob());if(id!==renderId){{URL.revokeObjectURL(b);return}}if(previewUrl)URL.revokeObjectURL(previewUrl);previewUrl=b;setSheet('preview',b,x);previewStatus('',false)}}catch(e){{if(id===renderId)previewStatus('导出预览生成失败，点此重试',true)}}}}
function sizeSheet(sheet){{
    if(!sheet.page)return;
    const width=Math.max(1,Math.round(sheet.page.width*zoom));
    const height=Math.max(1,Math.round(sheet.page.height*zoom));
    sheet.image.style.width=width+'px';
    sheet.image.style.height=height+'px';
    if(sheet.canvas){{
        if(sheet.canvas.width!==width)sheet.canvas.width=width;
        if(sheet.canvas.height!==height)sheet.canvas.height=height;
    }}
}}
function setSheet(key,url,page){{
    const sheet=sheets.find(item=>item.element.id===key);
    sheet.image.onload=()=>{{
        if(page.page!==cur)return;
        sheet.page=page;
        if(fitWidth)applyZoom(fitScale(page),document.activeElement!==$('zoominput'));
        sizeSheet(sheet);
        if(sheet.canvas)draw(false);
    }};
    sheet.image.src=url;
}}
function previewStatus(text,retry){{let el=$('previewstatus');el.textContent=text;el.hidden=!text;el.classList.toggle('retry',!!retry);el.onclick=retry?()=>show(cur):null}}
async function loadOcrLines(){{let token=++ocrRequestId,number=cur,x=p?.pages?.[cur-1];$('ocrchecked').checked=!!x?.ocr_checked;$('ocrchecked').disabled=x?.stage!=='ready';if(!$('ocrpanel').open)return;$('ocrlines').replaceChildren();$('ocrstatus').textContent='正在读取本页识别行…';try{{let data=await api('/api/pdf/ocr-lines/'+sid+'/'+number);if(token!==ocrRequestId||number!==cur)return;if(!data.available){{$('ocrstatus').textContent=x?.stage!=='ready'?'本页识别尚未完成。':'此项目未保存逐行数据；可重试本页识别后查看。';return}}$('ocrstatus').textContent='共 '+data.lines.length+' 行；OCR 人工核对：'+(data.checked?'已确认':'尚未确认')+'。此状态与候选处置分别记录。';if(!data.lines.length)$('ocrstatus').textContent+=' 未识别到文字仍须核对原页。';for(let line of data.lines){{let row=document.createElement('button');row.type='button';row.className='ocr-row';row.setAttribute('aria-pressed',String(ocrSelection?.page===cur&&ocrSelection?.index===line.index));row.append(document.createTextNode(line.index+'. '+(line.text||'（空白行）')));let meta=document.createElement('small');meta.textContent='OCR 分值：'+(line.confidence===null?'未提供':line.confidence.toFixed(2))+' · '+(line.bbox?'点击定位原页':'无可靠坐标，请在原页查找')+(line.issues.length?' · '+line.issues.join('；'):'');row.append(meta);row.onclick=()=>{{ocrSelection={{...line,page:cur}};for(let button of $('ocrlines').querySelectorAll('button'))button.setAttribute('aria-pressed',String(button===row));draw();if(!line.bbox)return;updateOcrMarker().scrollIntoView({{block:'center',inline:'nearest',behavior:'smooth'}});}};$('ocrlines').append(row)}}}}catch(e){{if(token===ocrRequestId)$('ocrstatus').textContent=e.message}}}}
$('ocrpanel').ontoggle=()=>loadOcrLines();
$('ocrchecked').onchange=()=>change('ocr-review',{{page:cur,checked:$('ocrchecked').checked}});
$('imageReviewed').onchange=()=>change('review',{{page:cur,manual_confirm:$('imageReviewed').checked}});
function updateWarn(){{let el=$('pagewarn');if(!p){{el.textContent='';el.style.display='none';return}}let x=p.pages&&p.pages[cur-1],w=[];
if(['failed','cancelled'].includes(p.stage)&&p.error)w.push({{severity:p.stage==='failed'?'error':'warn',text:'PDF文件处理失败：'+p.error+'。请检查文件后重试。'}});
if(x&&x.stage==='ready'){{
let imageFailed=['failed','partial'].includes(x.pixel_detection);$('imageReview').hidden=!imageFailed;$('imageReviewed').checked=x.manual_confirm===true&&x.reviewed===true&&x.reviewed_content_revision===(x.content_revision||0);
if(imageFailed)w.push({{severity:'error',text:'本页图像检测未完成：'+(x.pixel_error||'请重试本页识别')+'。请重试，或人工核对并补框后勾选本页确认。'}});
if(x.ocr==='failed')w.push({{severity:'error',text:'本页识别失败：'+(x.error||'未能识别出文字')+'。未识别内容将按原文导出，建议重试本页识别或人工检查。'}});
if(x.ocr==='empty')w.push({{severity:'warn',text:'本页未识别到文字，请确认确无敏感内容。'}});
if(x.ocr_supplement==='failed'||x.ocr_supplement==='empty')w.push({{severity:x.ocr_supplement==='failed'?'error':'warn',text:'本页未取得补充OCR结果，请人工检查文字层可能未覆盖的可见内容。'}});
}}
let suppressedRows=(p.scan_stats&&p.scan_stats.below_display_floor_by_page)||[],suppressed=suppressedRows.find(row=>Number(row.page)===cur);if(suppressed&&suppressed.count)w.push({{severity:'warn',text:'本页另有 '+suppressed.count+' 条低置信命中未列入候选清单。'}});
if(x&&x.stage==='ready'){{let stats=x.ocr_line_stats||{{}};let dropped=x.dropped_lines||0;let lineIssues=Object.values(stats).reduce((a,v)=>a+(v||0),0);if(lineIssues||dropped)w.push({{severity:'warn',text:'本页有 '+(lineIssues+dropped)+' 行OCR结果未完整纳入，可能存在漏检，建议人工检查。'}});}}
el.replaceChildren();el.classList.toggle('error',w.some(item=>item.severity==='error'));if(!w.length){{el.style.display='none';return}}
let title=document.createElement('div');title.className='parse-title';title.textContent='无法安全脱敏的内容（'+(warnOpen?'点击收起':'点击查看详情')+'）';title.onclick=()=>{{warnOpen=!warnOpen;updateWarn()}};el.append(title);
if(warnOpen)w.forEach(item=>{{let row=document.createElement('div');row.className='parse-entry'+(item.severity==='error'?' error':'');row.textContent=item.text;el.append(row)}});el.style.display='block'}}
function segButton(label,on,onclick){{let b=document.createElement('button');b.textContent=label;if(on)b.className='on';b.onclick=e=>{{e.stopPropagation();onclick()}};return b}}
function renderCandidates(){{if(!p)return;
let red=$('reditems');red.replaceChildren();
let pendingUn=pendingUnlocated();let pendingC=pendingCandidates();
if(pendingUn.length||pendingC.length){{let h=document.createElement('div');h.className='muted';h.style.marginBottom='6px';h.textContent='需你确认（'+(pendingUn.length+pendingC.length)+' 处，处理或明确保留后才能导出）';red.append(h)}}
for(let a of pendingUn){{let row=document.createElement('div');row.className='item red';let location=a.page?'第'+a.page+'页':'页码未知';row.append(document.createTextNode(location+' · '+a.label+' · '+a.value+' '));if(Number.isInteger(a.page)){{let go=segButton('去定位',false,async()=>{{await show(a.page);let el=$('locationStatus');if(!el){{el=document.createElement('div');el.id='locationStatus';$('source').parentNode.insertBefore(el,$('source'))}}el.textContent='正在定位：'+a.label+' · '+a.value+'。请检查当前页面和遮盖范围。';pendingUn.current=a;activeUnlocatedId=a.id;inspectedUnlocatedId=a.id;renderCandidates();}});row.append(go)}}
let linkedRegion=(p.regions||[]).find(r=>r.resolves_id===a.id&&r.page===a.page);if(linkedRegion){{let confirmCover=segButton('确认遮盖',false,()=>change('coverage-bind',{{page:Number.isInteger(a.page)?a.page:cur,candidate_refs:[{{collection:'unlocated_candidates',id:a.id}}],region_ids:[linkedRegion.id],coverage_confirmed:true}}));confirmCover.disabled=inspectedUnlocatedId!==a.id;confirmCover.title='先点击“去定位”查看页面，再确认当前遮盖已完整覆盖目标';row.append(confirmCover)}}
let keep=segButton('保留',a.status==='keep',()=>change('unlocated-keep',{{page:Number.isInteger(a.page)?a.page:cur,id:a.id}}));row.append(keep);red.append(row)}}
for(let a of pendingC){{let state=reviewState(a);let row=document.createElement('div');row.className='item red';row.append(document.createTextNode('第'+a.page+'页 · '+a.label+' · '+a.value+' '+(a.scope_review_required?'范围与正文重叠，请手工框选 ':state==='optional'?'尚未处理 ':'缺少可靠坐标 ')));if(state==='optional'&&!a.scope_review_required){{if(canAutoRedact(a))row.append(segButton(a.source==='pixel'?'整块遮盖':'自动处理',false,()=>change('candidate',{{page:a.page,id:a.id,selected:true}})));row.append(segButton('遮盖',false,()=>coverOne(a)))}}else{{let go=segButton('去定位',false,async()=>{{await show(a.page);let el=$('locationStatus');if(!el){{el=document.createElement('div');el.id='locationStatus';$('source').parentNode.insertBefore(el,$('source'))}}el.textContent='正在定位：'+a.label+' · '+a.value+'。请在原页拖动框选完整区域。';activeCandidateRef={{collection:'candidates',id:a.id}};}});row.append(go)}}let keep=segButton('保留',false,()=>change('candidate',{{page:a.page,id:a.id,selected:false}}));row.append(keep);red.append(row)}}
if(!pendingUn.length&&!pendingC.length){{let ok=document.createElement('div');ok.className='muted';ok.textContent='无待确认项。';red.append(ok)}}
let items=p.candidates.filter(a=>a.page===cur&&!['pending','optional'].includes(reviewState(a)));let host=$('items');host.replaceChildren();
let groups={{}};for(let a of items){{(groups[a.label]=groups[a.label]||[]).push(a)}}
for(let [label,group] of Object.entries(groups)){{let all=segButton('本页全部'+label+'（'+group.length+'）',false,()=>change('type-toggle',{{page:cur,label,selected:!group.every(x=>reviewState(x)==='redact'||reviewState(x)==='redact-box')}}));let div=document.createElement('div');div.className='item';div.append(all);host.append(div);
for(let a of group){{let st=reviewState(a);let row=document.createElement('div');row.className='item';let auto=st==='redact'||st==='redact-box';let cover=st==='covered'||st==='manual-covered';let kept=st==='keep'||st==='type-default-keep';
let seg=document.createElement('span');seg.className='seg';seg.append(segButton(a.source==='pixel'?'整块遮盖':'自动',auto,()=>change('candidate',{{page:cur,id:a.id,selected:true}})));seg.append(segButton('遮盖',cover,()=>coverOne(a)));seg.append(segButton('保留',kept,()=>change('candidate',{{page:cur,id:a.id,selected:false}})));
let hint='';if(a.entity_confidence!=null&&a.entity_confidence<0.50)hint=' · 实体把握较低，建议核对';if(a.auto_applied==='ocr_low')hint+=' · 机器按OCR低分自动按框处理';if(a.auto_applied==='coarse_geometry')hint+=' · 机器按行级框自动处理，可能含同行少量正文';
row.append(seg,document.createTextNode(` ${{a.value}} → ${{a.source==='pixel'?'整块遮盖':a.placeholder}} · ${{stateText(st)}}${{hint}}`));host.append(row)}}}}
for(let a of p.regions.filter(a=>a.page===cur)){{let div=document.createElement('item');div.className='item';div.append(document.createTextNode('手工遮盖 '));let b=document.createElement('button');b.textContent='删除';b.onclick=()=>change('region-delete',{{page:cur,id:a.id}});div.append(b);host.append(div)}}
updateSummary()}}
function pendingCandidates(){{return (p?.candidates||[]).filter(a=>['pending','optional'].includes(reviewState(a)))}}
function pendingUnlocated(){{return (p?.unlocated_candidates||[]).filter(a=>reviewState(a,'unlocated_candidates')==='pending')}}
async function coverOne(a){{await show(a.page);change('region-from-candidates',{{page:a.page,candidate_refs:[{{collection:'candidates',id:a.id}}]}})}}
function updateSummary(){{if(!p)return;let el=$('exportstatus');let ev=p.review_evaluation||{{}};let states=ev.states||[];let count=st=>states.filter(s=>s.state===st).length;let red=count('pending')+count('optional');let replaced=count('redact'),boxed=count('redact-box'),covered=count('covered')+count('manual-covered');let defaultKept=count('type-default-keep'),userKept=count('keep'),preserved=defaultKept+userKept+count('policy-excluded');let automatic=states.filter(s=>s.auto_applied&&['redact','redact-box'].includes(s.state)).length;
let line1='本次处置：替换 '+replaced+' 处、按框处理 '+boxed+' 处、人工遮盖 '+covered+' 处；机器自动处理 '+automatic+' 处；另有 '+preserved+' 处候选保留原文（按类型明确保留 '+defaultKept+' 处，手动保留 '+userKept+' 处）';
let line2=red?('待确认 '+red+' 处，处理或明确保留后才能导出'):'无待确认项';
el.textContent=p.stage==='processing'?'扫描中，完成后可导出。':p.stage==='exported'?'已导出。外发文件不含原件与映射表。':line1+'；'+line2+'。点「导出脱敏 PDF」即可。'}}
function updateOcrMarker(){{
    if(ocrSelection?.page!==cur||!ocrSelection.bbox)return;
    let marker=$('ocrfocus');
    if(!marker){{
        marker=document.createElement('div');
        marker.id='ocrfocus';
        $('source').append(marker);
    }}
    const [left,top,right,bottom]=ocrSelection.bbox;
    const page=p.pages[cur-1],canvas=sheets[0].canvas;
    const scaleX=canvas.width/page.width,scaleY=canvas.height/page.height;
    Object.assign(marker.style,{{position:'absolute',pointerEvents:'none',
        left:left*scaleX+'px',top:top*scaleY+'px',
        width:(right-left)*scaleX+'px',height:(bottom-top)*scaleY+'px'}});
    return marker;
}}
function draw(updateCandidates=true){{if(!p)return;let x=p.pages[cur-1],w=x.width,h=x.height,c=$('source').querySelector('canvas'),ctx=c.getContext('2d');ctx.clearRect(0,0,c.width,c.height);let sx=c.width/w,sy=c.height/h;if(!sx||!sy)return;
for(let a of p.candidates.filter(a=>a.page===cur)){{let state=reviewState(a),applied=['redact','redact-box','covered','manual-covered'].includes(state);ctx.strokeStyle=applied?'#0a8b5f':['keep','policy-excluded'].includes(state)?'#88939d':'#dc8b19';ctx.setLineDash(applied?[]:[5,4]);ctx.lineWidth=2;for(let b of candidateBoxes(a))ctx.strokeRect(b[0]*sx,b[1]*sy,(b[2]-b[0])*sx,(b[3]-b[1])*sy)}}
ctx.setLineDash([]);if(ocrSelection?.page===cur&&ocrSelection.bbox){{let b=ocrSelection.bbox;ctx.fillStyle='rgba(51,85,255,.15)';ctx.fillRect(b[0]*sx,b[1]*sy,(b[2]-b[0])*sx,(b[3]-b[1])*sy);ctx.strokeStyle='#3355ff';ctx.lineWidth=3;ctx.strokeRect(b[0]*sx,b[1]*sy,(b[2]-b[0])*sx,(b[3]-b[1])*sy)}}for(let a of p.regions.filter(a=>a.page===cur)){{let b=a.bbox;ctx.fillStyle='rgba(0,0,0,.3)';ctx.fillRect(b[0]*sx,b[1]*sy,(b[2]-b[0])*sx,(b[3]-b[1])*sy);ctx.strokeStyle='#0a8b5f';ctx.strokeRect(b[0]*sx,b[1]*sy,(b[2]-b[0])*sx,(b[3]-b[1])*sy)}}
if(drag){{ctx.strokeStyle='#d60';ctx.lineWidth=2;ctx.strokeRect(drag[0]*sx,drag[1]*sy,(drag[2]-drag[0])*sx,(drag[3]-drag[1])*sy)}}
updateOcrMarker();
if(updateCandidates)renderCandidates()}}
async function change(action,fields){{try{{await api('/api/pdf/update/'+sid,{{action,revision:p.revision,...fields}});let j=await api('/api/pdf/status/'+sid);setProject(j.project);if(p.stage==='processing'){{await refresh()}}else{{await show(cur);renderPolicy();updateSummary();}}}}catch(e){{let j=await api('/api/pdf/status/'+sid).catch(()=>null);if(j){{setProject(j.project);await show(cur);renderPolicy();updateSummary()}}err(e)}}}}
function pos(e){{let c=$('source').querySelector('canvas'),r=c.getBoundingClientRect(),x=p.pages[cur-1];return [Math.max(0,Math.min(x.width,(e.clientX-r.left)*x.width/r.width)),Math.max(0,Math.min(x.height,(e.clientY-r.top)*x.height/r.height))]}}
let canvas=$('source').querySelector('canvas'),start=null,base=null,activeUnlocatedId=null,activeCandidateRef=null,inspectedUnlocatedId=null;
canvas.onpointerdown=e=>{{if(!p||p.stage==='processing'||sheets[0].page?.page!==cur)return;let q=pos(e);activeRegion=(!activeCandidateRef&&!activeUnlocatedId)&&p.regions.find(a=>a.page===cur&&q[0]>=a.bbox[0]&&q[0]<=a.bbox[2]&&q[1]>=a.bbox[1]&&q[1]<=a.bbox[3]);if(activeRegion){{base=activeRegion.bbox.slice();start=q;drawMode=(Math.abs(q[0]-base[2])<10/zoom&&Math.abs(q[1]-base[3])<10/zoom)?'resize':'move';drag=base.slice()}}
else{{let hit=(!activeCandidateRef&&!activeUnlocatedId)&&p.candidates.find(a=>a.page===cur&&candidateBoxes(a).some(b=>q[0]>=b[0]&&q[0]<=b[2]&&q[1]>=b[1]&&q[1]<=b[3]));if(hit){{change('candidate',{{page:cur,id:hit.id,selected:!(reviewState(hit)==='redact'||reviewState(hit)==='redact-box')}});return}}
drawMode='add';drag=[q[0],q[1],q[0],q[1]]}}canvas.setPointerCapture(e.pointerId)}};
canvas.onpointermove=e=>{{if(!drag)return;let q=pos(e),pg=p.pages[cur-1];if(drawMode==='add'){{drag[2]=q[0];drag[3]=q[1]}}else if(drawMode==='resize'){{drag[2]=Math.max(base[0]+2,q[0]);drag[3]=Math.max(base[1]+2,q[1])}}else{{let dx=q[0]-start[0],dy=q[1]-start[1];dx=Math.max(-base[0],Math.min(pg.width-base[2],dx));dy=Math.max(-base[1],Math.min(pg.height-base[3],dy));drag=[base[0]+dx,base[1]+dy,base[2]+dx,base[3]+dy]}}draw()}};
canvas.onpointerup=e=>{{if(!drag)return;let b=[Math.min(drag[0],drag[2]),Math.min(drag[1],drag[3]),Math.max(drag[0],drag[2]),Math.max(drag[1],drag[3])],mode=drawMode,id=activeRegion&&activeRegion.id,resolvesId=activeUnlocatedId&&null;drag=null;activeRegion=null;drawMode='';
if(b[2]-b[0]<=2||b[3]-b[1]<=2){{draw();return}}
let payload={{page:cur,bbox:b}};if(id)payload.id=id;if(activeUnlocatedId)payload.resolves_id=activeUnlocatedId;else if(activeCandidateRef)payload.candidate_ref=activeCandidateRef;
if(activeUnlocatedId||activeCandidateRef){{let el=$('locationStatus');if(el)el.textContent='';activeUnlocatedId=null;activeCandidateRef=null}}
change(mode==='add'?'region-add':'region-update',payload)}};
$('undo').onclick=()=>change('undo',{{page:cur}});
$('prev').onclick=()=>show(cur-1);$('next').onclick=()=>show(cur+1);
$('cancel').onclick=async()=>{{try{{await api('/api/pdf/control/'+sid,{{action:'cancel'}});await refresh()}}catch(e){{err(e)}}}};
$('retry').onclick=async()=>{{try{{await api('/api/pdf/control/'+sid,{{action:'retry'}});await refresh()}}catch(e){{err(e)}}}};
$('retryPage').onclick=()=>change('retry-page',{{page:cur}});
$('syncCase').onclick=async()=>{{try{{let j=await api('/api/pdf/sync-case/'+sid,{{}});setProject(j.project);await refresh()}}catch(e){{err(e)}}}};
$('termAdd').onclick=async()=>{{try{{let label=$('termLabel').value.trim(),values=$('termValues').value.split(/[;；]/).map(x=>x.trim()).filter(Boolean);let j=await api('/api/pdf/term/'+sid,{{term:{{label,values}},scope:$('termCase').checked?'case':'document'}});setProject(j.project);$('termValues').value='';$('termLabel').value='';await refresh()}}catch(e){{err(e)}}}};
function fitScale(page){{
    const widths=sheets.map(({{pane}})=>{{
        const style=getComputedStyle(pane);
        return pane.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight);
    }});
    return Math.min(...widths)>0 ? Math.min(MAX_ZOOM_PERCENT/100,Math.min(...widths)/page.width) : zoom;
}}
function sheetOffset(sheet){{
    const bounds=sheet.element.getBoundingClientRect(),viewport=sheet.pane.getBoundingClientRect();
    return {{left:viewport.left-bounds.left,top:viewport.top-bounds.top}};
}}
function movePane(sheet,left,top){{
    const {{pane}}=sheet;
    const beforeLeft=pane.scrollLeft,beforeTop=pane.scrollTop;
    pane.scrollLeft+=left;
    pane.scrollTop+=top;
    if(pane.scrollLeft!==beforeLeft||pane.scrollTop!==beforeTop){{
        mirroredScroll.set(pane,[pane.scrollLeft,pane.scrollTop]);
    }}
}}
function alignPane(from,to){{
    if(from.page?.page!==cur||to.page?.page!==cur)return;
    const target=sheetOffset(from),current=sheetOffset(to);
    movePane(to,target.left-current.left,target.top-current.top);
}}
function applyZoom(scale,updateInput=true){{
    if(scale!==zoom){{
        const before=sheetOffset(scrollLeader);
        const ratio=scale/zoom;
        zoom=scale;
        sheets.forEach(sizeSheet);
        const after=sheetOffset(scrollLeader);
        const left=Math.max(0,before.left)*ratio-Math.max(0,after.left);
        const top=Math.max(0,before.top)*ratio-Math.max(0,after.top);
        movePane(scrollLeader,left,top);
        alignPane(scrollLeader,sheets.find(sheet=>sheet!==scrollLeader));
        if(sheets[0].page?.page===cur)draw(false);
    }}
    const input=$('zoominput');
    if(updateInput){{
        input.value=String(Math.round(zoom*100));
    }}
    $('zoomfit').setAttribute('aria-pressed',String(fitWidth));
}}
function clearZoomError(){{
    $('zoominput').removeAttribute('aria-invalid');
    $('zoomerror').hidden=true;
}}
function setManualZoom(percent){{
    fitWidth=false;
    clearZoomError();
    applyZoom(percent/100);
}}
$('zoomform').onsubmit=e=>{{
    e.preventDefault();
    const input=$('zoominput');
    const match=input.value.trim().match(/^([0-9]+)\s*[%％]?$/);
    const percent=match?Number(match[1]):NaN;
    if(!Number.isFinite(percent)||percent<MIN_ZOOM_PERCENT||percent>MAX_ZOOM_PERCENT){{
        input.setAttribute('aria-invalid','true');
        $('zoomerror').textContent='请输入 50 到 200 之间的整数百分比，例如 83%。';
        $('zoomerror').hidden=false;
        input.focus();
        return;
    }}
    setManualZoom(percent);
}};
$('zoominput').onkeydown=e=>{{
    if(e.key==='Escape'){{clearZoomError();applyZoom(zoom)}}
}};
function stepZoom(delta){{
    const percent=Math.round(zoom*100)+delta;
    setManualZoom(Math.min(MAX_ZOOM_PERCENT,Math.max(MIN_ZOOM_PERCENT,percent)));
}}
$('zoomin').onclick=()=>stepZoom(ZOOM_STEP);
$('zoomout').onclick=()=>stepZoom(-ZOOM_STEP);
$('zoomreset').onclick=()=>setManualZoom(100);
function updateFitZoom(){{
    const page=p?.pages[cur-1];
    if(fitWidth&&page?.width>0)applyZoom(fitScale(page),document.activeElement!==$('zoominput'));
}}
$('zoomfit').onclick=()=>{{
    fitWidth=true;
    clearZoomError();
    applyZoom(zoom);
    updateFitZoom();
}};
const zoomObserver=new ResizeObserver(updateFitZoom);
for(const sheet of sheets)zoomObserver.observe(sheet.pane);
async function doExport(confirm){{
clearExportGate();$('exportconfirm').style.display='none';$('exportstatus').textContent='';$('exportnotes').textContent='';
const j=await requestExportResult('/api/pdf/export/'+sid,{{
    method:'POST',headers:{{'Content-Type':'application/json','X-Local-Project':'1'}},
    body:JSON.stringify({{revision:p.revision,confirm:!!confirm}})
}},'生成脱敏 PDF');
if(!j.ok){{showExportGate(j);return}}
if(j.needs_confirm){{renderExportConfirm(j.red||[],j.soft||[]);return}}
$('exportstatus').textContent='导出完成。外发文件不含原件与映射表。';
$('exportnotes').textContent=(j.notes&&j.notes.length)?('导出提示（无需处理）：\n'+j.notes.join('\n')):'';
if(window.redactorNativeSave){{await window.redactorNativeSave.save(j.url)}}else{{location.href=j.url}}await refresh()}}
function renderExportConfirm(red,notes){{let box=$('exportconfirm');box.replaceChildren();let t=document.createElement('div');t.innerHTML='<b>导出前请知悉</b>';box.append(t);let ul=document.createElement('ul');red.forEach(s=>{{let li=document.createElement('li');li.textContent=s;ul.append(li)}});box.append(ul);if(notes&&notes.length){{let g=document.createElement('div');g.className='muted';g.style.marginTop='6px';g.textContent='以下为非阻断提示，无需处理：';let ul2=document.createElement('ul');notes.forEach(s=>{{let li=document.createElement('li');li.textContent=s;ul2.append(li)}});g.append(ul2);box.append(g)}}let row=document.createElement('div');row.className='toolbar';let go=document.createElement('button');go.className='primary';go.textContent='我已知悉，仍要导出';go.onclick=()=>doExport(true);let back=document.createElement('button');back.textContent='返回处理';back.onclick=()=>box.style.display='none';row.append(go,back);box.append(row);box.style.display='block'}}
$('export').onclick=()=>doExport(false);
$('original').onclick=async()=>{{try{{const r=await fetch('/api/pdf/original/'+sid,{{headers:{{'X-Local-Project':'1'}}}});if(!r.ok)throw Error((await r.json()).error||'原件不可用');const a=document.createElement('a'),u=URL.createObjectURL(await r.blob());a.href=u;a.download='原始PDF.pdf';a.click();setTimeout(()=>URL.revokeObjectURL(u),30000)}}catch(e){{err(e)}}}};
$('relink').onclick=()=>$('relinkFile').click();
$('relinkFile').onchange=async()=>{{try{{let file=$('relinkFile').files[0];if(!file)return;let fd=new FormData();fd.append('file',file);let r=await fetch('/api/pdf/relink/'+sid,{{method:'POST',headers:{{'X-Local-Project':'1'}},body:fd}}),j=await r.json();if(!r.ok)throw Error(j.error||'关联失败');$('error').textContent='原件校验通过，已重新关联'}}catch(e){{err(e)}}}};
let healthFailures=0;
setInterval(async function(){{if(document.hidden)return;try{{let r=await fetch('/health',{{cache:'no-store'}});if(!r.ok)throw Error('offline');let j=await r.json();if(j.service!=='contract_app_server')throw Error('offline');healthFailures=0;}}catch(e){{healthFailures++;if(healthFailures>=2&&!$('error').textContent)err(Error('Failed to fetch'));}}}},12000);
for(const [index,sheet] of sheets.entries()){{
    const {{pane}}=sheet;
    pane.addEventListener('scroll',()=>{{
        const previous=mirroredScroll.get(pane);
        mirroredScroll.delete(pane);
        if(previous?.[0]===pane.scrollLeft&&previous[1]===pane.scrollTop)return;
        scrollLeader=sheet;
        alignPane(sheet,sheets[1-index]);
    }},{{passive:true}});
}}
refresh();
</script></body></html>'''.encode('utf-8')
