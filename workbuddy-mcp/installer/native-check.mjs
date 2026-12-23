// Native bootstrap verification, not a replacement for a real WorkBuddy GUI journey.
import {readFile,writeFile,mkdir,mkdtemp,realpath,copyFile,readdir,access} from 'node:fs/promises';
import {join,resolve} from 'node:path';
import {tmpdir} from 'node:os';
import {spawn,spawnSync} from 'node:child_process';
import {createInterface} from 'node:readline';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
const archive=resolve(process.argv[2]),out=resolve(process.argv[3]);await mkdir(out,{recursive:true});
const xlsxRecovery=process.argv.includes('--xlsx-only');
const temp=await mkdtemp(join(tmpdir(),'workbuddy-one-click-')),base=join(temp,'安装目录'),profile=join(temp,'profile');
await mkdir(profile);await writeFile(join(profile,'mcp.json'),JSON.stringify({mcpServers:{keep:{command:'example-only',args:[]}}}));
const unpack=join(temp,'package');await mkdir(unpack);
const tar=process.platform==='win32'?join(process.env.SystemRoot||'C:\\Windows','System32','tar.exe'):'/usr/bin/tar';
// Copy only for the harness's tar argv; keep and verify the exact artifact bytes.
const harnessArchive=join(temp,'installer.tgz');await copyFile(archive,harnessArchive);
const extracted=spawnSync(tar,['-xzf','installer.tgz','-C','package'],{cwd:temp,encoding:'utf8',windowsHide:true});
assert.equal(extracted.status,0,extracted.stderr||extracted.error?.message);
const kit=join(unpack,'WorkBuddy-Document-Redactor');
const product=JSON.parse(await readFile(join(kit,'product.json'),'utf8'));
const windows=process.platform==='win32';
const env={...process.env,WORKBUDDY_REDACTOR_INSTALL_BASE:base,WORKBUDDY_CONFIG_DIR:profile,WORKBUDDY_REDACTOR_FORCE_MANAGED:'1',WORKBUDDY_REDACTOR_NONINTERACTIVE:'1'};
for(const key of ['DSH_REDACTOR_PYTHON','PYTHONHOME','PYTHONPATH','VIRTUAL_ENV'])delete env[key];
const entry=join(kit,windows?'Install-Windows.cmd':'Install-Mac.command');
const command=windows?process.env.ComSpec||'cmd.exe':'/bin/sh';
const args=windows?['/d','/c','Install-Windows.cmd']:[entry];
const report={platform:process.platform,arch:process.arch,installerArchiveSha256:createHash('sha256').update(await readFile(archive)).digest('hex'),realWorkBuddyUi:false,modelCalls:0,targetedXlsxRecovery:xlsxRecovery};
let child,ownerPid;
async function bootstrap(){
 await new Promise((ok,bad)=>{const p=spawn(command,args,{cwd:kit,env,stdio:['ignore','pipe','pipe'],windowsHide:true});let tail='';for(const stream of [p.stdout,p.stderr])stream.on('data',b=>{tail=(tail+b).slice(-3000);});p.on('error',bad);p.on('exit',code=>code===0?ok():bad(Error('Bootstrap failed: '+tail)));});
}
async function stop(){
 if(child&&child.exitCode===null){child.stdin.end();await Promise.race([new Promise(r=>child.once('exit',r)),new Promise(r=>setTimeout(r,2000))]);if(child.exitCode===null)child.kill();}
 if(ownerPid){
  assert.ok(Number.isSafeInteger(ownerPid)&&ownerPid>1);
  try{process.kill(ownerPid,'SIGTERM');}catch(e){if(e.code!=='ESRCH')throw e;}
  let stopped=false;for(let i=0;i<40;i++){try{process.kill(ownerPid,0);await new Promise(r=>setTimeout(r,100));}catch(e){if(e.code!=='ESRCH')throw e;stopped=true;break;}}
  if(!stopped)throw Error('OWNED_DAEMON_STILL_RUNNING');
 }
}
try{
 report.extractedRoots=await readdir(unpack);
 assert.ok(report.extractedRoots.includes('WorkBuddy-Document-Redactor'),'INSTALLER_ROOT_MISSING: '+JSON.stringify(report.extractedRoots));
 await access(entry);await access(command);report.entryPresent=true;report.commandPresent=true;
 const start=Date.now();await bootstrap();report.coldSeconds=+( (Date.now()-start)/1000).toFixed(2);
 const config=JSON.parse(await readFile(join(profile,'mcp.json'),'utf8')),service=config.mcpServers['document-redactor'];
 assert.equal(config.mcpServers.keep.command,'example-only');assert.ok((await realpath(service.command)).startsWith(await realpath(join(base,'runtimes'))));assert.equal(spawnSync(service.command,['--version'],{encoding:'utf8',windowsHide:true}).stdout.trim(),'v24.23.0');
 const receipt=JSON.parse(await readFile(join(base,'.one-click-installation.json'),'utf8'));assert.equal(receipt.prepared,true);assert.equal(receipt.runtimeVersion,product.runtimeVersion);
 const before=await readFile(join(profile,'mcp.json'),'utf8');await writeFile(join(base,'data','preserve.txt'),'existing project');
 if(!xlsxRecovery){const again=Date.now();await bootstrap();report.repeatSeconds=+((Date.now()-again)/1000).toFixed(2);assert.equal(await readFile(join(profile,'mcp.json'),'utf8'),before);assert.equal(await readFile(join(base,'data','preserve.txt'),'utf8'),'existing project');}
 child=spawn(service.command,service.args,{env:{...env,...service.env,CODEBUDDY_HOST:'workbuddy-desktop'},stdio:['pipe','pipe','pipe'],windowsHide:true});child.stderr.resume();
 let next=0;const pending=new Map();createInterface({input:child.stdout}).on('line',line=>{const v=JSON.parse(line);pending.get(v.id)?.(v);pending.delete(v.id);});
 const call=(method,params={})=>new Promise((ok,bad)=>{const id=++next,timer=setTimeout(()=>bad(Error('MCP_TIMEOUT')),20000);pending.set(id,v=>{clearTimeout(timer);v.error?bad(Error('MCP_ERROR')):ok(v.result);});child.stdin.write(JSON.stringify({jsonrpc:'2.0',id,method,params})+'\n');});
 assert.equal((await call('initialize',{protocolVersion:'2025-11-25',capabilities:{extensions:{'io.modelcontextprotocol/ui':{}}},clientInfo:{name:'one-click-installer-check',version:'1'}})).serverInfo.version,product.runtimeVersion);child.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n');
 const tools=await call('tools/list');assert.equal(tools.tools.length,5);assert.equal(tools.tools[0]._meta.workbuddy.ui.launchSurface,'panel');assert.equal((await call('tools/call',{name:'redaction_status',arguments:{}})).isError,undefined);
 // Match the real client's open -> resource-load flow; status alone is read-only.
 assert.equal((await call('tools/call',{name:'redaction_open',arguments:{}})).isError,undefined);
 const resources=await call('resources/list');
 const ui=await call('resources/read',{uri:resources.resources[0].uri});
 assert.equal(ui.contents[0].mimeType,'text/html;profile=mcp-app');report.formalOpenAndResourceLoad=true;
 const state=JSON.parse(await readFile(join(base,'data','workbench-state.json'),'utf8'));ownerPid=state.pid;
 // Reuse the established formal Word review/export test against this installation.
 const ticket=await fetch(state.url,{redirect:'manual'});assert.equal(ticket.status,303);
 const cookie=ticket.headers.get('set-cookie').split(';')[0];
 const readyStarted=Date.now();
 while(true){
  const response=await fetch(state.origin+'/setup-status',{headers:{cookie},signal:AbortSignal.timeout(10000)});assert.equal(response.status,200);
  const value=await response.json();
  if(value.stage==='ready')break;
  if(value.stage==='error')throw Error('SERVICE_PREPARATION_FAILED: '+(value.setup?.code||'UNKNOWN'));
  if(Date.now()-readyStarted>180000)throw Error('SERVICE_READY_TIMEOUT');
  await new Promise(ok=>setTimeout(ok,1000));
 }
 report.serviceReadySeconds=+((Date.now()-readyStarted)/1000).toFixed(2);
 const testRoot=fileURLToPath(new URL('../test/',import.meta.url));
 const python=join(base,'data/workbench-data/environment',windows?'Scripts/python.exe':'bin/python');
 if(!xlsxRecovery){
 const docx=spawn(python,['-I',join(testRoot,'docx-roundtrip.py')],{env,stdio:['pipe','pipe','pipe'],windowsHide:true});
 let docxOut='',docxError='';docx.stdout.on('data',b=>{docxOut+=b;});docx.stderr.on('data',b=>{docxError=(docxError+b).slice(-2500);});
 docx.stdin.end(JSON.stringify({origin:state.origin,cookie,source:join(testRoot,'fixtures/sample.docx'),output:join(out,'docx')}));
 const docxCode=await new Promise((ok,bad)=>{docx.once('error',bad);docx.once('exit',ok);});
 assert.equal(docxCode,0,docxError);report.docx=JSON.parse(docxOut);
 }
 // Same exact installation: Excel export -> persisted choices -> native save.
 async function excelProbe(settings){
  const probe=spawn(python,['-I',join(testRoot,'xlsx-roundtrip.py')],{env,stdio:['pipe','pipe','pipe'],windowsHide:true});
  let stdout='',stderr='';probe.stdout.on('data',b=>{stdout+=b;});probe.stderr.on('data',b=>{stderr=(stderr+b).slice(-3000);});
  probe.stdin.end(JSON.stringify(settings));
  const code=await new Promise((ok,bad)=>{probe.once('error',bad);probe.once('exit',ok);});
  assert.equal(code,0,stderr);return JSON.parse(stdout);
 }
 const excelSettings={origin:state.origin,cookie,version:product.runtimeVersion,
   dataRoot:join(base,'data/workbench-data'),fixtures:join(testRoot,'fixtures/xlsx'),output:join(out,'xlsx')};
 report.xlsx=await excelProbe(excelSettings);
 await call('tools/call',{name:'redaction_close',arguments:{}});
 await call('tools/call',{name:'redaction_open',arguments:{}});
 // A real MCP Apps client mounts/reads the UI after open. Open alone only
 // returns UI metadata, by design; it does not start the stopped backend.
 const reopenedUi=await call('resources/read',{uri:resources.resources[0].uri});
 assert.equal(reopenedUi.contents[0].mimeType,'text/html;profile=mcp-app');
 report.formalReopenAndResourceLoad=true;
 const restartedAt=Date.now();
 while(true){
  const response=await fetch(state.origin+'/setup-status',{headers:{cookie},signal:AbortSignal.timeout(10000)});
  assert.equal(response.status,200);const value=await response.json();
  if(value.stage==='ready')break;
  if(value.stage==='error'||Date.now()-restartedAt>60000)throw Error('RESTART_FAILED: '+JSON.stringify({stage:value.stage,code:value.setup?.code}));
  await new Promise(ok=>setTimeout(ok,500));
 }
 report.xlsxRestart=await excelProbe({...excelSettings,verifyRestart:true,cases:report.xlsx.cases});
 await call('tools/call',{name:'redaction_close',arguments:{}});
 await stop();ownerPid=null;child=null;
 report.pass=true;report.managedNode=true;report.automaticPreparation=true;report.configPreserved=true;if(!xlsxRecovery)report.repeatIdempotent=true;report.tools=5;report.nativePanelDeclaration=true;
}catch(e){report.pass=false;report.error=e.message;process.exitCode=1;}finally{await stop();await writeFile(join(out,'result.json'),JSON.stringify(report,null,2)+'\n');}
console.log(JSON.stringify(report));
