import {readFile,writeFile,mkdir,copyFile,cp,lstat,readdir,chmod} from 'node:fs/promises';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {build as buildRuntime} from '../workbuddy-mcp/marketplace/prepare.mjs';
import {assemble} from '../workbuddy-mcp/installer/assemble.mjs';
const here=dirname(fileURLToPath(import.meta.url)),repo=dirname(here);
const json=async p=>JSON.parse(await readFile(p,'utf8'));
const sha=b=>createHash('sha256').update(b).digest('hex');
async function files(root,prefix=''){
 const out={};for(const n of (await readdir(join(root,prefix))).sort()){
  const name=prefix?prefix+'/'+n:n,s=await lstat(join(root,name));
  if(s.isSymbolicLink())throw Error('SOURCE_LINK_NOT_ALLOWED');
  if(s.isDirectory())Object.assign(out,await files(root,name));
  else if(s.isFile())out[name]=sha(await readFile(join(root,name)));
  else throw Error('SPECIAL_FILE_NOT_ALLOWED');
 }return out;
}
async function pack(root,output,name,prefix){
 execFileSync('/usr/bin/tar',['-czf',join(output,name),'-C',dirname(root),prefix],{stdio:'pipe'});
 return {file:name,sha256:sha(await readFile(join(output,name))),bytes:(await lstat(join(output,name))).size};
}

async function stageUnified({p,core,engineFiles,engineSha,staging}) {
 await mkdir(staging,{recursive:true});
 const kitName='文书脱敏工作台-'+p.version,kit=join(staging,kitName);await mkdir(kit);
 await cp(join(here,'runtime'),join(kit,'app'),{recursive:true});
 for(const n of Object.keys(engineFiles)){await mkdir(dirname(join(kit,'app/engine',n)),{recursive:true});await copyFile(join(core,n),join(kit,'app/engine',n));}
 await chmod(join(kit,'app/engine/core/scripts/pdf_vision_ocr'),0o755);
 for(const n of ['install.mjs','launch.mjs','skills.mjs','kimi-work.mjs','THIRD-PARTY-NOTICES.txt','开始使用.md'])await copyFile(join(here,n),join(kit,n));
 const buildId=sha(JSON.stringify({engineFiles,runtime:p.runtime_sources,installer:sha(await readFile(join(here,'install.mjs'))),launcher:sha(await readFile(join(here,'launch.mjs')))})).slice(0,12);
 const releaseProduct={...p,build:buildId,engine_sha256:engineSha};delete releaseProduct.runtime_sources;delete releaseProduct.engine_upstream;
 await writeFile(join(kit,'product.json'),JSON.stringify(releaseProduct,null,2)+'\n');
 let sh=await readFile(join(here,'bootstrap.template.sh'),'utf8');
 const values={NODE_VERSION:p.node.version,NODE_ARM_SHA:p.node.arm64,NODE_X64_SHA:p.node.x64,PY_VERSION:p.python.version,PY_RELEASE:p.python.release,PY_ARM_ASSET:p.python.arm64.asset,PY_ARM_SHA:p.python.arm64.sha256,PY_X64_ASSET:p.python.x64.asset,PY_X64_SHA:p.python.x64.sha256};
 for(const [k,v]of Object.entries(values)){if(!/^[\w.-]+$/.test(v))throw Error('INVALID_RUNTIME_PIN');sh=sh.replaceAll('__'+k+'__',v);}
 if(/__[A-Z_]+__/.test(sh))throw Error('UNRESOLVED_PIN');
 await writeFile(join(kit,'安装文书脱敏工作台.command'),sh,{mode:0o755});
 // Tutorials and original synthetic fixtures are explicit, optional build inputs.
 for(const [env,name]of [['REDACTOR_RELEASE_GUIDE','图文教程'],['REDACTOR_RELEASE_SAMPLES','合成测试']])if(process.env[env])await cp(resolve(process.env[env]),join(kit,name),{recursive:true});
 const manifest={name:p.name,version:p.version,build:buildId,engine:p.engine,engine_sha256:engineSha,files:await files(kit)};
 await writeFile(join(kit,'MANIFEST.json'),JSON.stringify(manifest,null,2)+'\n');
 return {kit,kitName,build:buildId};
}
export async function build(output){
 const p=await json(join(here,'product.json')),baseline=await json(join(repo,'workbuddy-mcp/engine-baseline.json'));
 if(p.version!==p.engine||baseline.version!==p.version)throw Error('RELEASE_VERSION_MISMATCH');
 const core=join(repo,'001-contract-desensitizer/04-dsh-plugin');
 for(const [n,h]of Object.entries(baseline.files))if(sha(await readFile(join(core,n)))!==h)throw Error('ENGINE_BASELINE_CHANGED: '+n);
 for(const [n,h]of Object.entries(p.runtime_sources))if(sha(await readFile(join(here,'runtime',n)))!==h)throw Error('BRIDGE_CHANGED: '+n);
 // Only explicitly pinned repair files may differ from the accepted release.
 const engineChanges={};
 for(const [n,h]of Object.entries(p.engine_upstream.files))if(!['package.json','README.md'].includes(n)&&baseline.files[n]!==h){
  if(p.engine_changes?.[n]!==baseline.files[n])throw Error('ENGINE_LOGIC_CHANGED: '+n);
  engineChanges[n]={before:h,after:baseline.files[n]};
 }
 await mkdir(output,{recursive:false});await mkdir(join(output,'stage'));
 const dsh=join(output,'stage','package');await mkdir(dsh);
 for(const n of Object.keys(baseline.files)){await mkdir(dirname(join(dsh,n)),{recursive:true});await copyFile(join(core,n),join(dsh,n));}
 const artifacts=[await pack(dsh,output,p.distributions.dsh,'package')];
 const wb=await buildRuntime(join(output,'workbuddy-runtime'));
 const old=await json(join(repo,'workbuddy-mcp/installer/product.json'));
 const product={...old,installerVersion:p.version,runtimeVersion:p.version,runtimeArchive:wb.archive.split('/').pop(),runtimeSha256:wb.sha256};
 await writeFile(join(repo,'workbuddy-mcp/installer/product.json'),JSON.stringify(product,null,2)+'\n');
 const installer=await assemble({runtime:wb.archive,output:join(output,'workbuddy-installer'),product,archiveName:p.distributions.workbuddy,guide:process.env.REDACTOR_RELEASE_GUIDE,samples:process.env.REDACTOR_RELEASE_SAMPLES});
 await copyFile(installer.archive,join(output,p.distributions.workbuddy));
 artifacts.push({file:p.distributions.workbuddy,sha256:installer.sha256,bytes:(await lstat(installer.archive)).size});
 const {kit,kitName}=await stageUnified({p,core,engineFiles:baseline.files,engineSha:artifacts[0].sha256,staging:join(output,'stage')});
 artifacts.push(await pack(kit,output,p.distributions.kimi_codex_macos,kitName));
 await writeFile(join(output,'SHA256SUMS-'+p.version+'.txt'),artifacts.map(a=>a.sha256+'  '+a.file).join('\n')+'\n');
 const record={version:p.version,engine:p.engine,engineUpstream:p.engine_upstream.version,executableEngineUnchanged:Object.keys(engineChanges).length===0,engineChanges,artifacts,workbuddyRuntime:wb,unifiedKit:kit,engineFiles:baseline.files};
 await writeFile(join(output,'BUILD.json'),JSON.stringify(record,null,2)+'\n');return record;
}
export async function correctUnified(output) {
 const record=await json(join(output,'BUILD.json')),p=await json(join(here,'product.json'));
 if(record.version!==p.version)throw Error('RELEASE_VERSION_MISMATCH');
 const core=join(repo,'001-contract-desensitizer/04-dsh-plugin');
 for(const [n,h]of Object.entries(record.engineFiles))if(sha(await readFile(join(core,n)))!==h)throw Error('ENGINE_BASELINE_CHANGED: '+n);
 for(const [n,h]of Object.entries(p.runtime_sources))if(sha(await readFile(join(here,'runtime',n)))!==h)throw Error('BRIDGE_CHANGED: '+n);
 const previous=record.artifacts.find(a=>a.file===p.distributions.kimi_codex_macos);
 for(const a of record.artifacts)if(sha(await readFile(join(output,a.file)))!==a.sha256)throw Error('RELEASE_ASSET_CHANGED');
 const staging=join(output,'unified-corrected');
 await mkdir(staging,{recursive:false});
 const {kit,kitName,build}=await stageUnified({p,core,engineFiles:record.engineFiles,engineSha:record.artifacts[0].sha256,staging});
 const artifact=await pack(kit,staging,p.distributions.kimi_codex_macos,kitName);
 const superseded=join(output,'superseded');await mkdir(superseded,{recursive:true});
 await copyFile(join(output,previous.file),join(superseded,previous.sha256+'-'+previous.file));
 await copyFile(join(staging,artifact.file),join(output,artifact.file));
 record.artifacts=record.artifacts.map(a=>a.file===artifact.file?artifact:a);record.unifiedKit=kit;
 record.unifiedCorrection={build,reason:'Retire the authenticated older workbench owner during an upgrade; immutable build identity preserves earlier installations and user data',previousSha256:previous.sha256,otherArtifactsChanged:false};
 await writeFile(join(output,'BUILD.json'),JSON.stringify(record,null,2)+'\n');
 await writeFile(join(output,'SHA256SUMS-'+p.version+'.txt'),record.artifacts.map(a=>a.sha256+'  '+a.file).join('\n')+'\n');
 return {build,artifact,kit};
}
// Publishing the illustrated guide never rebuilds a runtime or changes an installer.
export async function refreshReleaseGuides(output) {
 const record=await json(join(output,'BUILD.json')),guide=join(here,'tutorial');
 const kits=[{kit:join(output,'workbuddy-installer-corrected/WorkBuddy-Document-Redactor'),folder:'guide',file:record.artifacts[1].file},{kit:record.unifiedKit,folder:'图文教程',file:record.artifacts[2].file}];
 const corrections=[];
 for(const item of kits){
  const manifestPath=join(item.kit,'MANIFEST.json'),m=await json(manifestPath);
  for(const [n,h]of Object.entries(m.files))if(sha(await readFile(join(item.kit,n)))!==h)throw Error('PACKAGE_CHANGED_BEFORE_GUIDE_UPDATE');
  await cp(guide,join(item.kit,item.folder),{recursive:true});
  const updated=await files(item.kit);delete updated['MANIFEST.json'];
  for(const [n,h]of Object.entries(m.files))if(!n.startsWith(item.folder+'/')&&updated[n]!==h)throw Error('EXECUTABLE_CHANGED_DURING_GUIDE_UPDATE');
  m.files=updated;await writeFile(manifestPath,JSON.stringify(m,null,2)+'\n');
  const old=record.artifacts.find(a=>a.file===item.file);
  await copyFile(join(output,old.file),join(output,'superseded',old.sha256+'-'+old.file));
  const artifact=await pack(item.kit,output,item.file,item.kit.split('/').pop());
  record.artifacts=record.artifacts.map(a=>a.file===item.file?artifact:a);
  corrections.push({file:item.file,previousSha256:old.sha256,sha256:artifact.sha256,onlyGuideAndManifestChanged:true});
 }
 record.guidePublication={corrections,allExecutableFilesUnchanged:true,ciReusedOnUnchangedInstallerAndRuntime:true};
 await writeFile(join(output,'BUILD.json'),JSON.stringify(record,null,2)+'\n');
 await writeFile(join(output,'SHA256SUMS-'+record.version+'.txt'),record.artifacts.map(a=>a.sha256+'  '+a.file).join('\n')+'\n');
 return corrections;
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 if(process.argv.length!==3)throw Error('Use: node client-integration/build-release.mjs <new-output-directory>');
 const r=await build(resolve(process.argv[2]));console.log(JSON.stringify({version:r.version,artifacts:r.artifacts}));
}
