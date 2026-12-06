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
export async function build(output){
 const p=await json(join(here,'product.json')),baseline=await json(join(repo,'workbuddy-mcp/engine-baseline.json'));
 if(p.version!==p.engine||baseline.version!==p.version)throw Error('RELEASE_VERSION_MISMATCH');
 const core=join(repo,'001-contract-desensitizer/04-dsh-plugin');
 for(const [n,h]of Object.entries(baseline.files))if(sha(await readFile(join(core,n)))!==h)throw Error('ENGINE_BASELINE_CHANGED: '+n);
 for(const [n,h]of Object.entries(p.runtime_sources))if(sha(await readFile(join(here,'runtime',n)))!==h)throw Error('BRIDGE_CHANGED: '+n);
 // All executable engine files must still be the accepted dev.7 baseline.
 for(const [n,h]of Object.entries(p.engine_upstream.files))if(!['package.json','README.md'].includes(n)&&baseline.files[n]!==h)throw Error('ENGINE_LOGIC_CHANGED: '+n);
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
 const kitName='文书脱敏工作台-'+p.version,kit=join(output,'stage',kitName);await mkdir(kit);
 await cp(join(here,'runtime'),join(kit,'app'),{recursive:true});
 await cp(dsh,join(kit,'app/engine'),{recursive:true});
 await chmod(join(kit,'app/engine/core/scripts/pdf_vision_ocr'),0o755);
 for(const n of ['install.mjs','launch.mjs','skills.mjs','kimi-work.mjs','THIRD-PARTY-NOTICES.txt','开始使用.md'])await copyFile(join(here,n),join(kit,n));
 const releaseProduct={...p,engine_sha256:artifacts[0].sha256};delete releaseProduct.runtime_sources;delete releaseProduct.engine_upstream;
 await writeFile(join(kit,'product.json'),JSON.stringify(releaseProduct,null,2)+'\n');
 let sh=await readFile(join(here,'bootstrap.template.sh'),'utf8');
 const values={NODE_VERSION:p.node.version,NODE_ARM_SHA:p.node.arm64,NODE_X64_SHA:p.node.x64,PY_VERSION:p.python.version,PY_RELEASE:p.python.release,PY_ARM_ASSET:p.python.arm64.asset,PY_ARM_SHA:p.python.arm64.sha256,PY_X64_ASSET:p.python.x64.asset,PY_X64_SHA:p.python.x64.sha256};
 for(const [k,v]of Object.entries(values)){if(!/^[\w.-]+$/.test(v))throw Error('INVALID_RUNTIME_PIN');sh=sh.replaceAll('__'+k+'__',v);}
 if(/__[A-Z_]+__/.test(sh))throw Error('UNRESOLVED_PIN');
 await writeFile(join(kit,'安装文书脱敏工作台.command'),sh,{mode:0o755});
 // Tutorials and original synthetic fixtures are explicit, optional build inputs.
 for(const [env,name]of [['REDACTOR_RELEASE_GUIDE','图文教程'],['REDACTOR_RELEASE_SAMPLES','合成测试']])if(process.env[env])await cp(resolve(process.env[env]),join(kit,name),{recursive:true});
 const manifest={name:p.name,version:p.version,engine:p.engine,engine_sha256:artifacts[0].sha256,files:await files(kit)};
 await writeFile(join(kit,'MANIFEST.json'),JSON.stringify(manifest,null,2)+'\n');
 artifacts.push(await pack(kit,output,p.distributions.kimi_codex_macos,kitName));
 await writeFile(join(output,'SHA256SUMS-'+p.version+'.txt'),artifacts.map(a=>a.sha256+'  '+a.file).join('\n')+'\n');
 const record={version:p.version,engine:p.engine,engineUpstream:p.engine_upstream.version,executableEngineUnchanged:true,artifacts,workbuddyRuntime:wb,unifiedKit:kit,engineFiles:baseline.files};
 await writeFile(join(output,'BUILD.json'),JSON.stringify(record,null,2)+'\n');return record;
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 if(process.argv.length!==3)throw Error('Use: node client-integration/build-release.mjs <new-output-directory>');
 const r=await build(resolve(process.argv[2]));console.log(JSON.stringify({version:r.version,artifacts:r.artifacts}));
}
