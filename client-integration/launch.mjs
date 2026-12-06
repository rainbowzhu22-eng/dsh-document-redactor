import {readFile} from 'node:fs/promises';
import {dirname,join,resolve} from 'node:path';
import {pathToFileURL,fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';

export async function localWorkbench(base) {
  const s=JSON.parse(await readFile(join(base,'installation.json'),'utf8'));
  if(s.owner!=='document-redactor-unified'||(s.build&&!/^[a-f0-9]{12}$/.test(s.build))||s.target!==join(resolve(base),'app-'+s.version+(s.build?'-'+s.build:'')))throw Error('INVALID_INSTALLATION');
  for(const [name,hash] of Object.entries(s.bridge)) {
    if(name.includes('..')||name.startsWith('/'))throw Error('INVALID_INSTALLATION');
    if(createHash('sha256').update(await readFile(join(s.target,name))).digest('hex')!==hash)throw Error('WORKBENCH_CHANGED');
  }
  process.env.DOCUMENT_REDACTOR_PROFILE='universal';
  process.env.DOCUMENT_REDACTOR_HOME=join(base,'data');
  process.env.DSH_REDACTOR_PYTHON=s.python;
  const {connectWorkbench}=await import(pathToFileURL(join(s.target,'workbuddy-mcp/owner-client.mjs')));
  return connectWorkbench();
}

export async function launch(base,action) {
  const w=await localWorkbench(base);
  if(action==='handoff') {
    const t=await w.widget();
    if(!/^http:\/\/127\.0\.0\.1:\d+$/.test(t.origin)||!t.url.startsWith(t.origin+'/ticket/')||!/^\/ticket\/[a-f0-9]{64}$/.test(t.url.slice(t.origin.length)))throw Error('INVALID_HANDOFF');
    return t;
  }
  if(action==='open'){await w.open();return {opened:'browser'};}
  if(action==='status')return w.service.snapshot();
  if(action==='stop')return w.service.stop();
  if(action==='rules-context')return w.rulesContext();
  if(action==='rules-submit') {
    let raw='';for await(const part of process.stdin){raw+=part;if(Buffer.byteLength(raw)>196608)throw Error('PLAN_TOO_LARGE');}
    const v=JSON.parse(raw);if(Object.keys(v).sort().join(',')!=='id,plan')throw Error('INVALID_PLAN');
    return w.submitRules(v.id,v.plan);
  }
  throw Error('INVALID_ACTION');
}

if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)) {
  try {
    if(process.argv.length!==3||!['handoff','open','status','stop','rules-context','rules-submit'].includes(process.argv[2]))throw Error('INVALID_ACTION');
    console.log(JSON.stringify(await launch(dirname(fileURLToPath(import.meta.url)),process.argv[2])));
  }catch{console.error('工作台连接未完成，请重新运行安装入口或稍后重试。');process.exitCode=1;}
}
