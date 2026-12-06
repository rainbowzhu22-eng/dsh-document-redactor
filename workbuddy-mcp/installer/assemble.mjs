import {readFile,writeFile,mkdir,copyFile,chmod,readdir,mkdtemp,cp,rm,lstat} from 'node:fs/promises';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
import {spawnSync} from 'node:child_process';
const HERE=dirname(fileURLToPath(import.meta.url));
const sha=b=>createHash('sha256').update(b).digest('hex');
async function manifestFiles(root,prefix=''){
 const files={};for(const name of (await readdir(join(root,prefix))).sort()){
  if(!/^[\x20-\x7e]+$/.test(name))throw Error('INSTALLER_FILENAME_MUST_BE_ASCII');
  const path=prefix?prefix+'/'+name:name,s=await lstat(join(root,path));
  if(s.isSymbolicLink())throw Error('INSTALLER_LINK_NOT_ALLOWED');
  if(s.isDirectory())Object.assign(files,await manifestFiles(root,path));
  else if(s.isFile())files[path]=sha(await readFile(join(root,path)));else throw Error('INSTALLER_SPECIAL_FILE_NOT_ALLOWED');
 }return files;
}
export async function stage({runtime,output,product:providedProduct,guide,samples}){
 const product=providedProduct??JSON.parse(await readFile(join(HERE,'product.json'),'utf8'));
 if(sha(await readFile(runtime))!==product.runtimeSha256)throw Error('FROZEN_RUNTIME_CHANGED');
 await mkdir(output,{recursive:false});
 await writeFile(join(output,'product.json'),JSON.stringify(product,null,2)+'\n');
 for(const [source,name]of [['install.mjs','install.mjs'],['开始使用.md','README.md']])await copyFile(join(HERE,source),join(output,name));
 await copyFile(runtime,join(output,product.runtimeArchive));
 // Reuse the exact JS tar library already shipped in the frozen accepted runtime.
 // Extraction here runs only on the Mac/Linux build host, never on Windows.
 const temporary=await mkdtemp(join(dirname(output),'.bootstrap-tar-'));
 try{
  const r=spawnSync('/usr/bin/tar',['-xzf',resolve(runtime),'-C',temporary],{encoding:'utf8'});
  if(r.status!==0)throw Error('BOOTSTRAP_LIBRARY_EXTRACTION_FAILED');
  const library=join(temporary,'package/node_modules/tar'),p=JSON.parse(await readFile(join(library,'package.json'),'utf8'));
  if(p.name!=='tar'||p.version!==product.bootstrapTarVersion)throw Error('BOOTSTRAP_LIBRARY_VERSION_MISMATCH');
  await cp(library,join(output,'bootstrap-tar'),{recursive:true});
 }finally{await rm(temporary,{recursive:true,force:true});}
 const values={NODE_VERSION:product.nodeVersion,NODE_ARM_SHA:product.node['darwin-arm64'],NODE_X64_SHA:product.node['darwin-x64'],NODE_WIN_SHA:product.node['win-x64']};
 for(const [template,name]of [['install-macos.template.sh','Install-Mac.command'],['install-windows.template.cmd','Install-Windows.cmd']]){
  let body=await readFile(join(HERE,template),'utf8');
  for(const [key,value]of Object.entries(values)){if(!/^[\w.-]+$/.test(value))throw Error('INVALID_PIN');body=body.replaceAll('__'+key+'__',value);}
  if(/__[A-Z_]+__/.test(body))throw Error('UNRESOLVED_PIN');
  if(name.endsWith('.cmd'))body=body.replace(/\r?\n/g,'\r\n');
  await writeFile(join(output,name),body,{mode:0o755});
 }
 if(guide){
  await cp(resolve(guide),join(output,'guide'),{recursive:true});
  await writeFile(join(output,'START-HERE.html'),'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=guide/index.html"><title>文书脱敏工作台图文教程</title><a href="guide/index.html">打开图文教程</a></html>');
 }
 if(samples)await cp(resolve(samples),join(output,'samples'),{recursive:true});
 const files=await manifestFiles(output);
 await writeFile(join(output,'MANIFEST.json'),JSON.stringify({name:product.name,version:product.installerVersion,runtimeSha256:product.runtimeSha256,files},null,2)+'\n');
 return product;
}
export async function assemble({runtime,output,product,archiveName,guide,samples}){
 const root=join(output,'WorkBuddy-Document-Redactor');await mkdir(output,{recursive:false});
 const p=await stage({runtime,output:root,product,guide,samples}),archive=join(output,archiveName??('WorkBuddy-文书脱敏工作台-'+p.installerVersion+'.tar.gz'));
 const r=spawnSync('tar',['-czf',archive,'-C',output,'WorkBuddy-Document-Redactor'],{encoding:'utf8'});if(r.status!==0)throw Error('ASSEMBLY_FAILED');
 const digest=sha(await readFile(archive));await writeFile(join(output,'SHA256SUMS.txt'),digest+'  '+archive.split(/[\\/]/).pop()+'\n');
 return {root,archive,sha256:digest,runtimeRepacked:false,runtimeSha256:p.runtimeSha256};
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 if(process.argv.length!==4)throw Error('Use: node assemble.mjs <frozen runtime TGZ> <new output directory>');
 console.log(JSON.stringify(await assemble({runtime:resolve(process.argv[2]),output:resolve(process.argv[3])})));
}
