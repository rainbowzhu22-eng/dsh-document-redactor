import assert from 'node:assert/strict';
import { mkdtemp, mkdir, readFile, writeFile, rm, realpath, symlink, cp, readdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { execFileSync } from 'node:child_process';
import vm from 'node:vm';
import test from 'node:test';
import { createNativeExports } from '../native-export.mjs';

const repo=fileURLToPath(new URL('../../',import.meta.url));
const uiSource=process.env.REDACTOR_TEST_UI_SOURCE||join(repo,'001-contract-desensitizer/04-dsh-plugin/core/scripts/contract_app_ui.py');
const scripts=JSON.parse(execFileSync('python3',['-B','-c',[
  'import importlib.util,json,re,sys',
  'sys.path.insert(0,sys.argv[2])',
  'spec=importlib.util.spec_from_file_location("directory_test_ui",sys.argv[1])',
  'ui=importlib.util.module_from_spec(spec);spec.loader.exec_module(ui)',
  'page=ui.build_review_page("abcdef012345",{"filename":"sample.txt"}).decode()',
  'print(json.dumps(re.findall(r"<script>(.*?)</script>",page,re.S)))',
].join('\n'),uiSource,join(repo,'001-contract-desensitizer/04-dsh-plugin/core/scripts')],{encoding:'utf8'}));
const review=scripts.find(text=>text.includes('async function saveOutputs'));

function page(native, picker){
  const handlers={},elements={};
  for(const id of ['pickDir','resetDir','dirState','optJson'])elements[id]={checked:false,hidden:true,addEventListener(type,fn){handlers[id+':'+type]=fn;}};
  const context={document:{getElementById:id=>elements[id]},window:{showDirectoryPicker:picker,redactorNativeSave:native,addEventListener(){}},esc:x=>x,URL,setTimeout};
  vm.createContext(context);
  vm.runInContext(review.slice(review.indexOf('var dirHandle = null;'),review.indexOf('function sleep')),context);
  return {context,elements,handlers};
}

async function fixture(t){
  const root=await realpath(await mkdtemp(join(tmpdir(),'redactor-directory-')));
  t.after(()=>rm(root,{recursive:true,force:true}));
  const directory=join(root,'chosen');await mkdir(directory);
  const sid='abcdef012345',out=join(root,'sessions',sid,'out');await mkdir(out,{recursive:true});
  await writeFile(join(out,'sample.txt'),'actual completed export');
  await writeFile(join(root,'sessions',sid,'original.txt'),'private original');
  return {root,directory,sid,out};
}

test('embedded directory action bypasses an exposed but non-responsive WebView picker',async()=>{
  let choices=0,browserCalls=0;
  const native={status:async()=>({selected:false,path:'/default'}),choose:async()=>{choices++;return {selected:true,path:'/chosen'};}};
  const p=page(native,()=>{browserCalls++;return new Promise(()=>{});});
  await Promise.resolve();
  const action=p.handlers['pickDir:click']();await Promise.resolve();await Promise.resolve();
  assert.equal(choices,1);assert.equal(browserCalls,0);await action;
  assert.match(p.elements.dirState.textContent,/保存文件夹：\/chosen/);assert.equal(p.elements.pickDir.disabled,false);
});

test('directory cancellation preserves the chosen folder and failure remains visible and retryable',async()=>{
  const native={status:async()=>({selected:true,path:'/chosen'}),choose:async()=>({selected:true,path:'/chosen',cancelled:true})};
  const p=page(native);await Promise.resolve();await p.handlers['pickDir:click']();
  assert.match(p.elements.dirState.textContent,/已取消选择.*\/chosen/);
  native.choose=async()=>{throw Error('picker unavailable');};await p.handlers['pickDir:click']();
  assert.match(p.elements.dirState.textContent,/未能选择文件夹/);assert.equal(p.elements.pickDir.disabled,false);
});

test('ordinary browser directory selection still uses its own supported picker',async()=>{
  let calls=0;
  const p=page(undefined,async()=>{calls++;return {name:'Downloads',queryPermission:async()=> 'granted'};});
  await p.handlers['pickDir:click']();assert.equal(calls,1);assert.equal(p.context.dirHandle.name,'Downloads');
});

test('embedded export waits for native saving and retains separate mapping consent',async()=>{
  const calls=[];const native={status:async()=>({selected:true,path:'/chosen'}),save:async url=>{calls.push(url);return {folder:'/chosen',name:'sample.txt'};}};
  const p=page(native);p.context.confirmMappingDownload=()=>false;
  vm.runInContext(review.slice(review.indexOf('async function saveOutputs'),review.indexOf('function renderSaved')),p.context);
  const output={output_url:'/download/abcdef012345/sample.txt',output_name:'sample.txt',mapping_url:'/download/abcdef012345/sample.mapping.json'};
  let result=await p.context.saveOutputs(output);assert.equal(result.folder,'/chosen');assert.equal(calls.length,1);
  p.elements.optJson.checked=true;await p.context.saveOutputs(output);assert.equal(calls.length,2);assert.equal(p.elements.optJson.checked,false);
  p.elements.optJson.checked=true;p.context.confirmMappingDownload=()=>true;await p.context.saveOutputs(output);assert.equal(calls.length,4);
});

test('directory input rejects relative paths, files and missing folders without changing the current destination',async t=>{
  const f=await fixture(t),manager=createNativeExports(f.root);await manager.setDirectory(f.directory);
  for(const path of ['relative/path',null,join(f.root,'missing'),join(f.out,'sample.txt')])await assert.rejects(manager.setDirectory(path));
  assert.equal((await manager.status()).path,f.directory);
});

test('chosen directory receives exact completed bytes; collisions never overwrite existing files or links',async t=>{
  const f=await fixture(t),opened=[];const manager=createNativeExports(f.root,{open:async p=>opened.push(p)});
  await manager.setDirectory(f.directory);await writeFile(join(f.directory,'sample.txt'),'existing file');
  const a=await manager.save(f.sid,'sample.txt');assert.equal(a.name,'sample (1).txt');
  assert.equal(await readFile(a.path,'utf8'),'actual completed export');assert.equal(await readFile(join(f.directory,'sample.txt'),'utf8'),'existing file');
  await symlink(join(f.root,'sessions',f.sid,'original.txt'),join(f.directory,'sample (2).txt'));
  const b=await manager.save(f.sid,'sample.txt');assert.equal(b.name,'sample (3).txt');
  await manager.open(a.alias);await manager.reveal(a.alias);assert.deepEqual(opened,[a.path,f.directory]);
  await assert.rejects(manager.save(f.sid,'../original.txt'));await assert.rejects(manager.save(f.sid,'original.txt'));
  await symlink(join(f.out,'sample.txt'),join(f.out,'linked.txt'));await assert.rejects(manager.save(f.sid,'linked.txt'));
  await assert.rejects(manager.open('../sample.txt'));assert.equal(await readFile(join(f.root,'sessions',f.sid,'original.txt'),'utf8'),'private original');
});

test('reset returns to the default destination without modifying the already saved file',async t=>{
  const f=await fixture(t),manager=createNativeExports(f.root);await manager.setDirectory(f.directory);
  const saved=await manager.save(f.sid,'sample.txt');await manager.reset();
  assert.equal((await manager.status()).selected,false);assert.equal(await readFile(saved.path,'utf8'),'actual completed export');
});

test('folder browsing returns only visible child directories and does not change the selected destination',async t=>{
  const f=await fixture(t),downloads=join(f.root,'Downloads');await mkdir(downloads);
  await mkdir(join(downloads,'合同 甲'));await mkdir(join(downloads,'.hidden'));
  await writeFile(join(downloads,'private-document.txt'),'not a directory');
  await symlink(f.directory,join(downloads,'linked-folder'));
  const manager=createNativeExports(f.root,{homeDirectory:f.root});
  const initial=await manager.listDirectories();assert.equal(initial.path,downloads);
  assert.deepEqual(initial.entries.map(entry=>entry.name),['合同 甲']);assert.equal(initial.parent,f.root);
  assert.ok(initial.shortcuts.some(item=>item.label==='下载'));assert.equal(initial.writable,true);
  await manager.setDirectory(f.directory);await manager.listDirectories(downloads);
  assert.equal((await manager.status()).path,f.directory);
  await assert.rejects(manager.listDirectories(join(downloads,'private-document.txt')));
  await assert.rejects(manager.listDirectories('relative/path'));await assert.rejects(manager.listDirectories(downloads,-1));
});

test('folder browsing paginates one level without dropping later folders',async t=>{
  const f=await fixture(t),manager=createNativeExports(f.root,{homeDirectory:f.root});
  await Promise.all(Array.from({length:103},(_,i)=>mkdir(join(f.directory,'目录'+i))));
  const a=await manager.listDirectories(f.directory),b=await manager.listDirectories(f.directory,a.next_offset);
  assert.equal(a.entries.length,100);assert.equal(a.next_offset,100);assert.equal(b.entries.length,3);assert.equal(b.next_offset,null);
  assert.equal(new Set([...a.entries,...b.entries].map(item=>item.path)).size,103);
});

test('unreadable initial Downloads falls back without changing the saved destination',async t=>{
  const f=await fixture(t),downloads=join(f.root,'Downloads');await mkdir(downloads);
  const manager=createNativeExports(f.root,{homeDirectory:f.root,readDirectory:async(path,options)=>{
    if(path===downloads)throw Object.assign(Error('permission denied'),{code:'EPERM'});
    return readdir(path,options);
  }});
  const before=await manager.status(),view=await manager.listDirectories();
  assert.equal(view.path,f.root);assert.equal(view.fallback,true);assert.equal(view.unavailable,undefined);
  assert.ok(view.entries.some(x=>x.name==='chosen'));assert.deepEqual(await manager.status(),before);
  const blocked=await manager.listDirectories(downloads);
  assert.equal(blocked.unavailable,true);assert.equal(blocked.writable,false);assert.deepEqual(blocked.entries,[]);
  assert.equal(blocked.parent,f.root);assert.ok(blocked.shortcuts.some(x=>x.path===f.root));
  await manager.setDirectory(f.directory);const saved=await manager.save(f.sid,'sample.txt');
  assert.equal(await readFile(saved.path,'utf8'),'actual completed export');
});

test('even when no readable start exists, shortcuts and parent navigation remain available',async t=>{
  const f=await fixture(t);await mkdir(join(f.root,'Downloads'));
  const manager=createNativeExports(f.root,{homeDirectory:f.root,readDirectory:async()=>{
    throw Object.assign(Error('permission denied'),{code:'EACCES'});
  }});
  const view=await manager.listDirectories();assert.equal(view.unavailable,true);
  assert.equal(view.parent,f.root);assert.ok(view.shortcuts.length);assert.equal(view.writable,false);
  assert.equal((await manager.status()).selected,false);
});

for(const distribution of ['workbuddy-mcp','client-integration/runtime/workbuddy-mcp']){
  test(distribution+' native directory routes require session, same origin and exact commands',async t=>{
    const f=await fixture(t);let settings=0;
    const manager=createNativeExports(f.root,{homeDirectory:f.root});const set=manager.setDirectory;manager.setDirectory=async path=>{settings++;return set(path);};
    let moduleUrl=new URL('../../'+distribution+'/workbench-server.mjs',import.meta.url);
    if(distribution.startsWith('client-integration/')){
      // This source is shipped beside engine/, not executed from its repository storage layout.
      const adapter=join(f.root,'adapter');
      await cp(join(repo,distribution),adapter,{recursive:true,filter:path=>!path.includes('/node_modules')});
      await symlink(join(repo,'001-contract-desensitizer/04-dsh-plugin'),join(f.root,'engine'),'dir');
      process.env.DOCUMENT_REDACTOR_PACKAGE_LAYOUT='portable';moduleUrl=pathToFileURL(join(adapter,'workbench-server.mjs'));
    }
    const {createWorkbench}=await import(moduleUrl);
    const w=await createWorkbench({runtime:{root:f.root},nativeExports:manager});t.after(()=>w.close());
    const opened=await fetch(w.ticket(true),{redirect:'manual'}),cookie=opened.headers.get('set-cookie').split(';')[0];
    const call=(command,headers={cookie,origin:w.origin})=>fetch(w.origin+'/native-export',{method:'POST',headers,body:JSON.stringify(command)});
    assert.equal((await call({action:'set-directory',directory:f.directory},{})).status,403);
    assert.equal((await call({action:'set-directory',directory:f.directory},{cookie,origin:'https://other.invalid'})).status,403);
    assert.equal((await call({action:'set-directory',directory:f.directory,path:f.directory})).status,400);assert.equal(settings,0);
    assert.equal((await call({action:'list-directories'},{})).status,403);
    assert.equal((await call({action:'list-directories'},{cookie,origin:'https://other.invalid'})).status,403);
    assert.equal((await call({action:'list-directories',file:'private-document.txt'})).status,400);
    const listing=await call({action:'list-directories'});assert.equal(listing.status,200);
    assert.ok((await listing.json()).entries.some(item=>item.name==='chosen'));
    assert.equal((await call({action:'list-directories',directory:f.root,offset:-1})).status,400);
    assert.equal((await call({action:'set-directory',directory:f.directory})).status,200);assert.equal(settings,1);
    const result=await call({action:'save',sid:f.sid,name:'sample.txt'});assert.equal(result.status,200);
    const value=await result.json();assert.equal(value.folder,f.directory);assert.equal(await readFile(value.path,'utf8'),'actual completed export');
    assert.equal((await call({action:'save',sid:f.sid,name:'../original.txt'})).status,400);
  });
}
