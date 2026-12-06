import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,writeFile,readFile,rm,readdir,cp,stat} from 'node:fs/promises';
import {join,resolve,dirname} from 'node:path';
import {createHash} from 'node:crypto';
import {tmpdir} from 'node:os';
import {spawn,spawnSync} from 'node:child_process';
import {pathToFileURL} from 'node:url';
import {stage} from './assemble.mjs';
import {install,verifyKit} from './install.mjs';
const artifact=process.env.WORKBUDDY_FROZEN_RUNTIME;
let root,kit,expectedRuntime;
test.before(async()=>{assert.ok(artifact,'WORKBUDDY_FROZEN_RUNTIME required');expectedRuntime=JSON.parse(await readFile(join(dirname(resolve(artifact)),'BUILD.json'),'utf8'));root=await mkdtemp(join(tmpdir(),'workbuddy-installer-'));kit=join(root,'source');await stage({runtime:resolve(artifact),output:kit});});
test.after(async()=>{await rm(root,{recursive:true,force:true});});
async function fixture(){const base=await mkdtemp(join(root,'case-'));return {base,source:kit,configPath:join(base,'profile','mcp.json'),prepare:false};}
test('one-click entries preserve pins and frozen package, with no policy or global runtime changes',async()=>{
 const p=await verifyKit(kit);assert.equal(p.runtimeVersion,expectedRuntime.version);
 const mac=join(kit,'Install-Mac.command');assert.equal(spawnSync('/bin/sh',['-n',mac]).status,0);
 const cmd=await readFile(join(kit,'Install-Windows.cmd'),'utf8');assert.ok(cmd.includes(p.node['win-x64']));assert.ok(!/ExecutionPolicy|Set-ExecutionPolicy|npm install|setx /i.test(cmd));
 const sh=await readFile(mac,'utf8');assert.ok(sh.includes(p.node['darwin-arm64']));assert.ok(sh.includes(p.node['darwin-x64']));
});
test('fresh automatic registration preserves unrelated connector and user preferences',async()=>{
 const f=await fixture();f.base=join(f.base,'安装 目录');f.configPath=join(f.base,'profile/mcp.json');await mkdir(f.base);await mkdir(join(f.base,'profile'));const before={mcpServers:{other:{command:'example',args:['--local']}},preferences:{model:'unchanged'}};await writeFile(f.configPath,JSON.stringify(before));
 const r=await install(f);assert.equal(r.registered,true);const c=JSON.parse(await readFile(f.configPath));assert.deepEqual(c.mcpServers.other,before.mcpServers.other);assert.deepEqual(c.preferences,before.preferences);assert.equal(c.mcpServers['document-redactor'].command,process.execPath);
 const backup=(await readdir(f.base)).find(n=>n.startsWith('mcp-backup-'));assert.deepEqual(JSON.parse(await readFile(join(f.base,backup))),before);
 const chinese=Object.entries(expectedRuntime.sourceHashes).filter(([path])=>/[^\x00-\x7f]/.test(path));assert.equal(chinese.length,3);
 for(const [path,digest]of chinese)assert.equal(createHash('sha256').update(await readFile(join(f.base,'runtime-'+expectedRuntime.version,path))).digest('hex'),digest,'Chinese runtime member must retain its original name and bytes');
});
test('repeat installation is idempotent and preserves project data',async()=>{
 const f=await fixture();await install(f);await writeFile(join(f.base,'data','preserve.txt'),'existing project');const r=await install(f);assert.equal(r.changed,false);assert.equal(await readFile(join(f.base,'data','preserve.txt'),'utf8'),'existing project');assert.equal((await readdir(f.base)).filter(n=>n.startsWith('mcp-backup-')).length,0);
});
test('invalid JSON never overwrites or leaks original configuration',async()=>{
 const f=await fixture();await mkdir(join(f.base,'profile'));await writeFile(f.configPath,'{invalid');await assert.rejects(install(f),/不是有效JSON/);assert.equal(await readFile(f.configPath,'utf8'),'{invalid');
});
test('foreign connector is preserved instead of being replaced',async()=>{
 const f=await fixture();await mkdir(join(f.base,'profile'));const before=JSON.stringify({mcpServers:{'document-redactor':{command:'foreign'}}});await writeFile(f.configPath,before);await assert.rejects(install(f),/来源不同/);assert.equal(await readFile(f.configPath,'utf8'),before);
});
test('edited runtime and edited owned connector are preserved',async()=>{
 const f=await fixture();await install(f);const path=join(f.base,'runtime-'+expectedRuntime.version+'/adapter/version.mjs');await writeFile(path,'edited');await assert.rejects(install(f),/被修改/);assert.equal(await readFile(path,'utf8'),'edited');
 const g=await fixture();await install(g);const c=JSON.parse(await readFile(g.configPath));c.mcpServers['document-redactor'].command='user edit';await writeFile(g.configPath,JSON.stringify(c));await assert.rejects(install(g),/来源不同/);
});
test('preparation failure leaves configuration unchanged and allows retry',async()=>{
 const f=await fixture();await mkdir(join(f.base,'profile'));await writeFile(f.configPath,'{}');await assert.rejects(install({...f,prepare:true,prepareRun:async()=>{throw Error('synthetic offline');}}),/synthetic offline/);assert.equal(await readFile(f.configPath,'utf8'),'{}');const r=await install(f);assert.equal(r.registered,true);
});
test('tampered installer and unsafe manifest path are rejected before writing configuration',async()=>{
 const f=await fixture(),copy=join(f.base,'kit');await cp(kit,copy,{recursive:true});await writeFile(join(copy,'install.mjs'),'tampered');await assert.rejects(install({...f,source:copy}),/校验失败/);
 const m=JSON.parse(await readFile(join(copy,'MANIFEST.json')));m.files={'../escape':'a'.repeat(64)};await writeFile(join(copy,'MANIFEST.json'),JSON.stringify(m));await assert.rejects(verifyKit(copy),/路径无效/);
});
test('one public version covers all three exact release artifacts and the Kimi/Codex engine',async()=>{
 const path=process.env.REDACTOR_RELEASE_BUILD;assert.ok(path,'REDACTOR_RELEASE_BUILD required');
 const build=JSON.parse(await readFile(path,'utf8'));assert.equal(build.artifacts.length,3);
 for(const a of build.artifacts)assert.equal(createHash('sha256').update(await readFile(join(dirname(path),a.file))).digest('hex'),a.sha256);
 const {verify}=await import('../../client-integration/install.mjs');const {product}=await verify(build.unifiedKit);
 assert.equal(product.version,build.version);assert.equal(product.engine,build.version);
 assert.match(product.build,/^[a-f0-9]{12}$/);
 const engine=join(build.unifiedKit,'app/engine');
 for(const [n,h]of Object.entries(build.engineFiles))assert.equal(createHash('sha256').update(await readFile(join(engine,n))).digest('hex'),h);
});
test('formal unified installer prepares both owned entries without touching real client configuration',async()=>{
 const build=JSON.parse(await readFile(process.env.REDACTOR_RELEASE_BUILD,'utf8'));
 const {install:unified}=await import('../../client-integration/install.mjs');
 const base=join(root,'unified'),r=await unified({source:build.unifiedKit,base,skills:join(root,'skills'),prepareOnly:true,clients:['codex','kimi-work']});
 assert.equal(r.version,build.version);assert.equal(r.results.codex.ok,true);assert.equal(r.results.kimi.ok,true);assert.equal(r.results.kimi.registered,false);
 const skill=await readFile(join(base,'prepared-codex/document-redactor-in-app/SKILL.md'),'utf8');assert.ok(skill.includes('open_in_codex'));assert.ok(skill.includes('queued'));
 const receipt=JSON.parse(await readFile(join(base,'installation.json')));
 assert.equal(receipt.target,join(base,'app-'+receipt.version+'-'+receipt.build));
 await mkdir(join(base,'data'),{recursive:true});await writeFile(join(base,'data/preserve.txt'),'existing document');
 await unified({source:build.unifiedKit,base,skills:join(root,'skills'),prepareOnly:true,clients:['codex','kimi-work']});
 assert.equal(await readFile(join(base,'data/preserve.txt'),'utf8'),'existing document');
 process.env.DOCUMENT_REDACTOR_PROFILE='universal';
 const {retirePreviousWorkbench}=await import(pathToFileURL(join(receipt.target,'workbuddy-mcp/owner-client.mjs')));
 const state=join(base,'previous-owner.json'),owner={pid:123,origin:'http://127.0.0.1:1234',ownerToken:'a'.repeat(64)};
 await writeFile(state,JSON.stringify(owner));
 await assert.rejects(retirePreviousWorkbench({adapterVersion:'old'},state,async()=>writeFile(state,JSON.stringify({...owner,ownerToken:'b'.repeat(64)}))),/OWNER_CHANGED_DURING_UPGRADE/);
 assert.equal(await retirePreviousWorkbench({adapterVersion:build.version},state),false);
 const child=spawn(process.execPath,['-e','setInterval(()=>{},1000)'],{stdio:'ignore'});
 try{await writeFile(state,JSON.stringify({...owner,pid:child.pid}));assert.equal(await retirePreviousWorkbench({adapterVersion:'old'},state,async action=>assert.equal(action,'stop')),true);}
 finally{try{child.kill();}catch{}}
});
