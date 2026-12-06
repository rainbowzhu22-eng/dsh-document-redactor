import {readFile,writeFile,mkdir,lstat,cp,rename,rm,chmod} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {join,resolve,dirname} from 'node:path';
import {homedir} from 'node:os';
import {fileURLToPath} from 'node:url';
import {createHash,randomUUID} from 'node:crypto';
import {spawnSync} from 'node:child_process';
import {ID,codexSkill,kimiSkill} from './skills.mjs';
import {findKimiWork} from './kimi-work.mjs';
const here=dirname(fileURLToPath(import.meta.url));
const sha=b=>createHash('sha256').update(b).digest('hex');
const sourceOf=o=>['source','sourcePath','source_path','path','dir','pluginDir'].map(k=>o[k]).find(v=>typeof v==='string'&&v);
const json=async p=>JSON.parse(await readFile(p,'utf8'));

export async function verify(root=here) {
 const m=await json(join(root,'MANIFEST.json'));
 for(const [name,hash] of Object.entries(m.files)){
  if(name.startsWith('/')||name.split(/[\\/]/).includes('..'))throw Error('INVALID_MANIFEST');
  if(!(await lstat(join(root,name))).isFile()||sha(await readFile(join(root,name)))!==hash)throw Error('PACKAGE_CHANGED');
 }
 const p=await json(join(root,'product.json'));
 if(p.version!==m.version||p.name!==m.name||p.engine!==m.engine||(p.build||'')!==(m.build||'')||(p.build&&!/^[a-f0-9]{12}$/.test(p.build)))throw Error('PRODUCT_BASELINE_MISMATCH');
 return {manifest:m,product:p};
}

async function ownedSkill(path) {
 const marker=await json(join(path,'.redactor-in-app-owner.json'));
 if(marker.kind!==ID||!marker.files||!Object.keys(marker.files).length||!marker.base)throw Error('FOREIGN_SKILL');
 for(const [name,hash] of Object.entries(marker.files)){
  if(name.startsWith('/')||name.split(/[\\/]/).includes('..')||sha(await readFile(join(path,name)))!==hash)throw Error('EDITED_SKILL');
 }
 return marker;
}

export async function install({base=join(homedir(),'Library/Application Support/Document Redactor Unified'),skills=join(process.env.CODEX_HOME||join(homedir(),'.codex'),'skills'),prepareOnly=false,clients=['auto'],source=here}={}) {
 base=resolve(base);skills=resolve(skills);source=resolve(source);
 const {manifest,product}=await verify(source);
 if(Number(process.versions.node.split('.')[0])<22)throw Error('需要Node.js22或更新版本，请双击安装入口自动准备。');
 const python=process.env.DSH_REDACTOR_PYTHON;
 if(!python||!existsSync(python)||spawnSync(python,['-I','-c','import sys,ssl,venv;assert sys.version_info>=(3,9)'],{timeout:10000,stdio:'ignore'}).status!==0)throw Error('请双击安装入口自动准备文书环境。');
 await mkdir(base,{recursive:true,mode:0o700});
 const old=await json(join(base,'installation.json')).catch(e=>{if(e.code==='ENOENT')return null;throw e;});
 if(old&&old.owner!=='document-redactor-unified')throw Error('已有安装来源不同，已保留。');
 const target=join(base,'app-'+product.version+(product.build?'-'+product.build:''));
 if(existsSync(target)){
  if(!(await lstat(target)).isDirectory())throw Error('INSTALL_CONFLICT');
  for(const [name,hash] of Object.entries(manifest.files).filter(([p])=>p.startsWith('app/'))){
   if(!(await lstat(join(target,name.slice(4)))).isFile()||sha(await readFile(join(target,name.slice(4))))!==hash)throw Error('INSTALLED_FILES_CHANGED');
  }
 }else{
  const temp=target+'.'+randomUUID()+'.tmp';
  try{await cp(join(source,'app'),temp,{recursive:true,force:false,errorOnExist:true});await rename(temp,target);}finally{await rm(temp,{recursive:true,force:true});}
 }
 // The frozen source snapshot lost this native helper's executable mode.
 // Restore only the manifest-verified bundled helper, including on repair installs.
 const ocr='app/engine/core/scripts/pdf_vision_ocr';
 if(!manifest.files[ocr])throw Error('OCR_HELPER_MISSING');
 await chmod(join(target,ocr.slice(4)),0o755);
 const bridge={};for(const name of ['owner-client.mjs','paths.mjs','run_local.mjs','workbench-server.mjs'])bridge['workbuddy-mcp/'+name]=sha(await readFile(join(target,'workbuddy-mcp',name)));
 await writeFile(join(base,'installation.json'),JSON.stringify({owner:'document-redactor-unified',version:product.version,build:product.build||undefined,engine:product.engine,target,python,bridge})+'\n',{mode:0o600});
 await cp(join(source,'launch.mjs'),join(base,'launch.mjs'));
 const launcher=join(base,'launch.mjs');
 const results={};const wants=c=>clients.includes('auto')||clients.includes(c);
 if(wants('codex')&&(prepareOnly||clients.includes('codex')||existsSync('/Applications/Codex.app')||existsSync(join(homedir(),'.codex')))) {
  const skillRoot=prepareOnly?join(base,'prepared-codex',ID):join(skills,ID);
  let previous=null;
  if(existsSync(skillRoot))previous=await ownedSkill(skillRoot);
  const skill=codexSkill(process.execPath,launcher);
  const ui='interface:\n  display_name: "文书脱敏工作台"\n  short_description: "在本机上传文书、逐项复核敏感内容并导出，自动选择可用的显示位置"\n  default_prompt: "使用 $'+ID+' 打开文书脱敏工作台。"\n';
  const unchanged=previous?.version===product.version&&previous.base===base&&previous.files['SKILL.md']===sha(skill)&&previous.files['agents/openai.yaml']===sha(ui);
  if(!unchanged){
  const temp=skillRoot+'.'+randomUUID()+'.tmp';await mkdir(join(temp,'agents'),{recursive:true,mode:0o700});
  await writeFile(join(temp,'SKILL.md'),skill,{mode:0o600});await writeFile(join(temp,'agents/openai.yaml'),ui,{mode:0o600});
  await writeFile(join(temp,'.redactor-in-app-owner.json'),JSON.stringify({kind:ID,version:product.version,base,files:{'SKILL.md':sha(skill),'agents/openai.yaml':sha(ui)}})+'\n',{mode:0o600});
  if(previous){const backup=join(base,'previous-codex-'+randomUUID());await rename(skillRoot,backup);try{await rename(temp,skillRoot);}catch(e){await rename(backup,skillRoot);throw e;}}
  else await rename(temp,skillRoot);
  }
  results.codex={ok:true,skill:skillRoot,status:unchanged?'unchanged':'installed',previousDataRoot:previous?.base||null};
 }
 const paths=findKimiWork();
 if(wants('kimi-work')&&(paths||prepareOnly||clients.includes('kimi-work'))) {
  const root=join(base,'kimi-plugin');
  if(existsSync(root)){
   const own=await json(join(root,'.redactor-in-app-owner.json'));
   if(own.base!==base)throw Error('FOREIGN_KIMI_PLUGIN');
   for(const [name,hash]of Object.entries(own.files))if(name.startsWith('/')||name.includes('..')||sha(await readFile(join(root,name)))!==hash)throw Error('EDITED_KIMI_PLUGIN');
  }
  await mkdir(join(root,'skills',ID),{recursive:true,mode:0o700});await mkdir(join(root,'locales'),{recursive:true,mode:0o700});
  const ui={displayName:product.name,shortDescription:'本机上传、复核、导出，自动选择显示位置',longDescription:'始终免费。文书和还原映射留在本机，应用内与浏览器共用工作台。',developerName:'星际搭档',tryPrompts:['打开文书脱敏工作台'],skillOverrides:{[ID]:{displayName:product.name,description:'打开同一本机文书脱敏工作台，供用户人工复核后导出。'}}};
  const plugin={name:ID,version:product.version,description:ui.shortDescription,author:'星际搭档',license:'MIT',skills:'./skills/',sessionStart:{skill:ID},interface:{defaultLocale:'zh-CN',locales:'./locales/',...ui,category:'PRODUCTIVITY',hostKind:'local',platforms:[],brandColor:{light:'#5b4085',dark:'#5b4085'}}};
  const files={};
  for(const [name,value]of Object.entries({'kimi.plugin.json':JSON.stringify(plugin,null,2)+'\n',[`skills/${ID}/SKILL.md`]:kimiSkill(process.execPath,launcher),'locales/zh-CN.json':JSON.stringify(ui)+'\n','locales/en-US.json':JSON.stringify({...ui,displayName:'Document Redactor'})+'\n','icon.svg':'<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128"><rect width="128" height="128" rx="24" fill="#5b4085"/><path d="M38 23h37l18 18v64H38z" fill="white"/></svg>'})) {await writeFile(join(root,name),value,{mode:0o600});files[name]=sha(value);}
  await writeFile(join(root,'.redactor-in-app-owner.json'),JSON.stringify({base,version:product.version,files})+'\n',{mode:0o600});
  if(!prepareOnly){
   if(!paths)throw Error('未找到Kimi Work，请先安装客户端后重试。');
   const registry=join(paths.share,'daimon/plugin-market/personal',ID+'.json');
   if(existsSync(registry)){
    const record=await json(registry),oldRoot=sourceOf(record);
    if(oldRoot&&resolve(oldRoot)!==resolve(root)){
     const owner=await json(join(oldRoot,'.redactor-in-app-owner.json'));
     if(!['0.2.0-alpha.3','0.3.0-beta.1'].includes(owner.version))throw Error('KIMI_SOURCE_CONFLICT');
     for(const [name,hash]of Object.entries(owner.files))if(name.startsWith('/')||name.includes('..')||sha(await readFile(join(oldRoot,name)))!==hash)throw Error('KIMI_SOURCE_EDITED');
    }else if(!oldRoot)throw Error('KIMI_SOURCE_CONFLICT');
   }
   const r=spawnSync(paths.python||python,[join(paths.scripts,'register_personal.py'),root,'--share-dir',paths.share,'--daimon-bin',paths.binary,'--node',process.execPath],{encoding:'utf8',timeout:30000,maxBuffer:1024*1024});
   if(r.status!==0)throw Error(r.status===7?'Kimi官方检查需要用户确认权利；未跳过。':'Kimi官方登记未完成，请重试安装入口。');
   const record=await json(registry);if(record.pluginVersion!==product.version||resolve(sourceOf(record)||'')!==resolve(root))throw Error('KIMI_REGISTRY_READBACK_FAILED');
  }
  results.kimi={ok:true,plugin:root,registered:!prepareOnly};
 }
 const shortcut=join(base,'打开文书脱敏工作台.command');
 await writeFile(shortcut,'#!/bin/sh\n'+"'"+process.execPath.replaceAll("'","'\\''")+"' '"+launcher.replaceAll("'","'\\''")+"' open\n",{mode:0o700});
 await writeFile(join(base,'安装结果.txt'),'文书脱敏工作台已安装。\n在Kimi Work或Codex说“打开文书脱敏工作台”。\nKimi请到“插件→个人”安装或更新“文书脱敏工作台”。\n同一工作台可在应用内或浏览器使用，共用文书和历史。\n',{mode:0o600});
 return {version:product.version,base,results,prepareOnly};
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
 try{
  const a=process.argv.slice(2),o={};for(let i=0;i<a.length;i++){if(a[i]==='--prepare-only'){o.prepareOnly=true;continue;}const k={'--base':'base','--skills-dir':'skills','--clients':'clients'}[a[i]];if(!k||!a[i+1])throw Error('INVALID_ARGUMENTS');o[k]=k==='clients'?a[++i].split(','):a[++i];}
  const r=await install(o);console.log('文书脱敏工作台已准备好：'+r.base);console.log('回到客户端说“打开文书脱敏工作台”。Kimi首次需在个人插件页点击安装或更新。');
 }catch(e){console.error('安装尚未完成：'+e.message);process.exitCode=1;}
}
