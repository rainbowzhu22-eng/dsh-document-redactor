import {readFile,writeFile,mkdir,lstat,rename,rm,readdir,chmod,copyFile} from 'node:fs/promises';
import {existsSync} from 'node:fs';
import {join,resolve,dirname,isAbsolute} from 'node:path';
import {homedir} from 'node:os';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {createHash,randomUUID} from 'node:crypto';
import {spawn,spawnSync} from 'node:child_process';
import {isDeepStrictEqual} from 'node:util';
const HERE=dirname(fileURLToPath(import.meta.url));
const OWNER='workbuddy-document-redactor-one-click';
const TAR=process.platform==='win32'?join(process.env.SystemRoot||'C:\\Windows','System32','tar.exe'):'/usr/bin/tar';
const sha=b=>createHash('sha256').update(b).digest('hex');
const json=async p=>JSON.parse(await readFile(p,'utf8'));
const regular=async p=>{const s=await lstat(p);if(!s.isFile()||s.isSymbolicLink())throw Error('不支持链接或特殊文件');};
const same=isDeepStrictEqual;
const pathSafe=p=>typeof p==='string'&&!isAbsolute(p)&&!p.split(/[\\/]/).some(s=>!s||s==='..'||s==='.')&&!p.includes('\0');
export function defaultBase(){return process.platform==='win32'?join(process.env.LOCALAPPDATA||join(homedir(),'AppData','Local'),'WorkBuddy Document Redactor Beta'):join(homedir(),'Library/Application Support/WorkBuddy Document Redactor Beta');}
export function defaultConfig(){return join(process.env.WORKBUDDY_CONFIG_DIR||process.env.CODEBUDDY_CONFIG_DIR||join(homedir(),'.workbuddy'),'mcp.json');}
export async function verifyKit(source=HERE){
 const product=await json(join(source,'product.json')),manifest=await json(join(source,'MANIFEST.json'));
 if(product.name!=='文书脱敏工作台'||!/^\d+\.\d+\.\d+-[\w.-]+$/.test(product.installerVersion)||!/^\d+\.\d+\.\d+-[\w.-]+$/.test(product.runtimeVersion))throw Error('安装版本无效');
 for(const [name,h]of Object.entries(manifest.files)){
  if(!pathSafe(name)||!/^[a-f0-9]{64}$/.test(h))throw Error('安装清单路径无效');
  await regular(join(source,name));if(sha(await readFile(join(source,name)))!==h)throw Error('安装文件校验失败');
 }
 if(manifest.files[product.runtimeArchive]!==product.runtimeSha256||sha(await readFile(join(source,product.runtimeArchive)))!==product.runtimeSha256)throw Error('运行包来源不一致');
 for(const name of ['install.mjs','product.json','Install-Mac.command','Install-Windows.cmd'])if(!manifest.files[name])throw Error('安装清单缺少必要入口');
 return product;
}
async function tree(root,prefix=''){
 const out={};for(const name of (await readdir(join(root,prefix))).sort()){
  const rel=prefix?prefix+'/'+name:name;if(rel==='.one-click-runtime.json')continue;
  const s=await lstat(join(root,rel));if(s.isSymbolicLink())throw Error('运行包含不支持的链接');
  if(s.isDirectory())Object.assign(out,await tree(root,rel));
  else if(s.isFile())out[rel]=sha(await readFile(join(root,rel)));else throw Error('运行包含特殊文件');
 }return out;
}
async function verifyRuntime(target,product){
 const receipt=await json(join(target,'.one-click-runtime.json'));
 if(receipt.owner!==OWNER||receipt.archiveSha256!==product.runtimeSha256)throw Error('现有安装来源不同，已保留');
 if(!same(await tree(target),receipt.files))throw Error('现有安装文件被修改，已保留');
}
async function prepareRuntime(target,home){
 await new Promise((ok,bad)=>{
  const child=spawn(process.execPath,[join(target,'adapter/marketplace-mcp.mjs'),'--prepare'],{env:{...process.env,DOCUMENT_REDACTOR_HOME:home},stdio:['ignore','pipe','pipe'],windowsHide:true});
  const cancel=()=>child.kill('SIGINT');process.once('SIGINT',cancel);process.once('SIGTERM',cancel);
  const timer=setTimeout(()=>child.kill('SIGTERM'),12*60*1000);
  const finish=()=>{clearTimeout(timer);process.off('SIGINT',cancel);process.off('SIGTERM',cancel);};
  const names={probing:'检查运行环境',downloading:'下载专用Python',extracting:'准备专用Python',venv:'准备文书处理环境',installing:'安装文书处理依赖',ready:'文书处理环境已就绪'};
  let buffer='',last='';child.stderr.on('data',b=>{buffer+=b;if(buffer.length>32768)buffer=buffer.slice(-32768);let i;while((i=buffer.indexOf('\n'))>=0){const line=buffer.slice(0,i);buffer=buffer.slice(i+1);try{const phase=JSON.parse(line).preparation;if(phase&&phase!==last){console.log(names[phase]||'正在准备文书处理环境，请稍候…');last=phase;}}catch{}}});
  child.stdout.resume();child.on('error',e=>{finish();bad(e);});child.on('exit',code=>{finish();code===0?ok():bad(Error('环境准备未完成，请检查网络后再次双击安装；已下载的环境会保留'));});
 });
}
export async function install({source=HERE,base=defaultBase(),configPath=defaultConfig(),prepare=true,plan=false,prepareRun=prepareRuntime}={}){
 source=resolve(source);base=resolve(base);configPath=resolve(configPath);
 const product=await verifyKit(source),target=join(base,'runtime-'+product.runtimeVersion),home=join(base,'data');
 const service={type:'stdio',command:process.execPath,args:[join(target,'adapter/marketplace-mcp.mjs')],env:{DOCUMENT_REDACTOR_HOME:home},timeout:120000};
 const marker=join(base,'.one-click-installation.json');
 let previous=null;if(existsSync(marker)){await regular(marker);previous=await json(marker);if(previous.owner!==OWNER||previous.base!==base)throw Error('现有安装记录来源不同，已保留');}
 let old,config={};if(existsSync(configPath)){await regular(configPath);old=await readFile(configPath,'utf8');try{config=JSON.parse(old);}catch{throw Error('WorkBuddy原配置不是有效JSON，未修改；请联系维护者处理');}}
 if(!config||Array.isArray(config)||typeof config!=='object'||config.mcpServers!==undefined&&(!config.mcpServers||Array.isArray(config.mcpServers)||typeof config.mcpServers!=='object'))throw Error('WorkBuddy原配置结构无效，未修改');
 const current=config.mcpServers?.['document-redactor'];
 if(current&&!same(current,service)&&!(previous?.configPath===configPath&&same(current,previous.service)))throw Error('已有来源不同的文书脱敏连接器，未覆盖；请联系维护者迁移，无需自行改配置');
 if(plan)return {name:product.name,version:product.installerVersion,runtimeVersion:product.runtimeVersion,base,configPath,preparesEnvironment:prepare,preservesOtherConnectors:true};
 if(Number(process.versions.node.split('.')[0])<22)throw Error('请双击安装入口自动准备Node.js');
 await mkdir(base,{recursive:true,mode:0o700});
 if(existsSync(target))await verifyRuntime(target,product);
 else{
  const stage=join(base,'.install-'+randomUUID());await mkdir(stage,{mode:0o700});
  try{
   // Windows tar can misencode non-ASCII argv. Node handles the source path;
   // run tar with ASCII relative paths inside the private staging directory.
   const windows=process.platform==='win32';
   const archive=windows?'runtime.tgz':join(source,product.runtimeArchive);
   if(windows)await copyFile(join(source,product.runtimeArchive),join(stage,archive));
   const tarOptions={encoding:'utf8',windowsHide:true,...(windows?{cwd:stage}:{})};
   const listing=spawnSync(TAR,['-tzf',archive],{...tarOptions,maxBuffer:2*1024*1024});
   if(listing.status!==0||listing.stdout.trim().split(/\r?\n/).some(n=>!n.startsWith('package/')||!pathSafe(n.replace(/\/$/,''))))throw Error('运行包目录无效');
   const r=spawnSync(TAR,['-xzf',archive,'-C',windows?'.':stage],{...tarOptions,maxBuffer:65536});if(r.status!==0)throw Error('运行包解包失败');
   const unpacked=join(stage,'package'),pkg=await json(join(unpacked,'package.json'));
   if(pkg.name!=='xingchen-workbuddy-document-redactor'||pkg.version!==product.runtimeVersion)throw Error('运行包版本不一致');
   // Permissions only: preserve every byte of the accepted runtime package.
   if(process.platform==='darwin'&&existsSync(join(unpacked,'engine/core/scripts/pdf_vision_ocr')))await chmod(join(unpacked,'engine/core/scripts/pdf_vision_ocr'),0o755);
   const files=await tree(unpacked);await writeFile(join(unpacked,'.one-click-runtime.json'),JSON.stringify({owner:OWNER,archiveSha256:product.runtimeSha256,files})+'\n',{mode:0o600});
   await rename(unpacked,target);
  }finally{await rm(stage,{recursive:true,force:true});}
 }
 await mkdir(home,{recursive:true,mode:0o700});if(prepare)await prepareRun(target,home);
 let backup=null,changed=!same(current,service);
 if(changed){
  if(old!==undefined){backup=join(base,'mcp-backup-'+Date.now()+'-'+randomUUID()+'.json');await writeFile(backup,old,{mode:0o600});}
  config.mcpServers||={};config.mcpServers['document-redactor']=service;
  await mkdir(dirname(configPath),{recursive:true,mode:0o700});
  const temp=configPath+'.redactor-'+randomUUID()+'.tmp';await writeFile(temp,JSON.stringify(config,null,2)+'\n',{mode:0o600});
  try{
   if(old===undefined?existsSync(configPath):(await readFile(configPath,'utf8'))!==old)throw Error('配置在安装期间发生变化，已保留，请再次双击安装');
   await rename(temp,configPath);
  }finally{await rm(temp,{force:true});}
 }
 if(!same((await json(configPath)).mcpServers['document-redactor'],service))throw Error('连接器回读验证失败');
 await writeFile(marker,JSON.stringify({owner:OWNER,version:product.installerVersion,runtimeVersion:product.runtimeVersion,base,configPath,service,archiveSha256:product.runtimeSha256,prepared:prepare,backup})+'\n',{mode:0o600});
 await writeFile(join(base,'安装结果.txt'),'文书脱敏工作台已安装并自动接入WorkBuddy。\n打开WorkBuddy，新建任务并说“打开文书脱敏工作台”。\n如果客户端要求信任此连接器，请在界面确认；若未热加载，按客户端提示刷新或重启一次。\n然后选择文书、复核并导出。原件、映射和历史保留在本机。\n',{mode:0o600});
 return {installed:true,prepared:prepare,registered:true,changed,runtimeVersion:product.runtimeVersion,base,configPath};
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 try{const a=process.argv.slice(2),o={};for(let i=0;i<a.length;i++){if(a[i]==='--plan'){o.plan=true;continue;}if(a[i]==='--skip-prepare'){o.prepare=false;continue;}const k={'--source':'source','--base':'base','--config':'configPath'}[a[i]];if(!k||!a[i+1])throw Error('安装参数无效');o[k]=a[++i];}
  const r=await install(o);if(o.plan)console.log(JSON.stringify(r));else console.log('安装完成。请打开WorkBuddy，新建任务并说“打开文书脱敏工作台”。首次出现信任提示时请确认。');
 }catch(e){console.error('安装尚未完成：'+e.message);process.exitCode=1;}
}
