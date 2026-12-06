const quote=s=>"'"+s.replaceAll("'","'\\''")+"'";
export const ID='document-redactor-in-app'; // Existing owned ID; public name is transport-neutral.
export function codexSkill(node,launcher) {
  const command=JSON.stringify(quote(node)+' '+quote(launcher));
  return `---
name: ${ID}
description: 打开本机文书脱敏工作台，供用户上传、人工复核和导出Word、PDF、TXT、Markdown、Excel。优先在应用内显示，无法使用时自动在浏览器继续。
---

# 文书脱敏工作台

用户说“打开文书脱敏工作台”时执行下面的固定交接，不要求用户选择版本或填写配置。文书、映射和历史留在同一本机服务，不读入聊天。

有浏览器工具时先只读列出当前聊天标签，existing只填写工具返回的唯一匹配 {origin,tabId:providerTabId}；没有匹配保留undefined。调用functions.exec完成下列逻辑。票据只在编排变量中交给官方面板，不打印或落盘。明确要求浏览器时将preferBrowser设为true，否则false。

\`\`\`js
const existing=undefined, preferBrowser=false;
const cmd=${command};
if(preferBrowser||typeof tools.mcp__codex_app__open_in_codex!=='function'){
  const r=await tools.exec_command({cmd:cmd+' open',max_output_tokens:300});text({ok:r.exit_code===0,surface:'browser'});exit();
}
const r=await tools.exec_command({cmd:cmd+' handoff',max_output_tokens:800});
if(r.exit_code!==0){text({ok:false,message:'本机工作台连接失败，请重试安装入口。'});exit();}
let t;try{t=JSON.parse(r.output);}catch{text({ok:false});exit();}
if(!/^http:\\/\\/127\\.0\\.0\\.1:\\d+$/.test(t.origin)||!t.url?.startsWith(t.origin+'/ticket/')||!/^\\/ticket\\/[a-f0-9]{64}$/.test(t.url.slice(t.origin.length))){text({ok:false});exit();}
try{
 const target={type:'browser',url:t.url};if(existing?.origin===t.origin&&existing.tabId)target.tabId=existing.tabId;
 const opened=await tools.mcp__codex_app__open_in_codex({target,placement:'right'});
 if(opened.isError)throw Error();
 text(JSON.parse(JSON.stringify(opened).replaceAll(t.url,t.origin+'/ticket/[redacted]').replace(/\\/ticket\\/[a-f0-9]{64}/g,'/ticket/[redacted]')));
}catch{const fallback=await tools.exec_command({cmd:cmd+' open',max_output_tokens:300});text({ok:fallback.exit_code===0,surface:'browser'});}
\`\`\`

queued只表示排队，切到当前聊天显示后由用户操作，不重复创建聊天或发送模型请求。页面上的“在浏览器中继续”会打开同一工作台。正常使用停止于打开，不代上传、读取页面正文／文书／数据目录／映射或替用户确认。用户明确授权合成材料验收时可执行该次QA。

用户在页面主动发起规则方案后，用同一固定命令的rules-context读取规则需求，再把{id,plan}通过stdin给rules-submit；plan含summary、edits，最多12项before/after。提交后等用户在页面确认，不自行应用。
`;
}
export function kimiSkill(node,launcher) {
  const cmd=quote(node)+' '+quote(launcher);
  return `---
name: ${ID}
description: 打开本机文书脱敏工作台供用户上传、人工复核和导出，优先使用当前应用的右侧浏览器，不可用时在系统浏览器继续。
---

# 文书脱敏工作台

用户说“打开文书脱敏工作台”时优先用原生InAppBrowser。可选择时先select_tools加载；缺失、权限未开或明确要求浏览器时，执行固定命令 ${cmd} open 后停止，说明已在浏览器继续，不让用户改配置。

应用内可用时：先InAppBrowser list_tabs列当前会话已有标签；再执行一次固定命令：
\`\`\`sh
${cmd} handoff
\`\`\`
解析origin与url，只接受http://127.0.0.1:端口和同origin的/ticket/加64位小写十六进制，不改写URL或沿用旧票据。带票据URL仅用于原生navigate，不向用户展示或写文件。调用一次InAppBrowser navigate，复用同origin工作台的实际tabId，没有才newTab:true；不传session、owner或conversationId。明确导航失败时只执行一次上面的open命令继续浏览器，不重试多个标签。

导航成功后停止，提示用户在页面点击“打开脱敏工具”，选择文件、复核、导出。原文、映射、历史共用本机服务，不snapshot/read_page/evaluate正文，不读取文书、数据目录或映射，不代上传／确认。只有用户明确授权合成材料QA时才可执行对应验收。无需新建项目、调用其他插件或更改模型。

页面内“在浏览器中继续”可以直接切换显示位置。只有用户主动发起规则方案后，用固定命令 ${cmd} rules-context读取规则需求，形成最多12项before/after的{id,plan} JSON，plan含summary、edits，通过stdin给 ${cmd} rules-submit；不写方案文件，不自行应用，等用户在页面确认。
`;
}
