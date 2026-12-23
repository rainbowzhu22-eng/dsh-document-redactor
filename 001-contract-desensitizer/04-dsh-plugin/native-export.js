import { mkdir, realpath, lstat, copyFile, chmod, access, readdir } from 'node:fs/promises';
import { constants } from 'node:fs';
import { join, relative, isAbsolute, sep, dirname, extname, basename, parse } from 'node:path';
import { homedir } from 'node:os';
import { randomBytes } from 'node:crypto';
import { spawn } from 'node:child_process';

export function openCommand(target, platform = process.platform) {
  if (platform === 'darwin') return ['/usr/bin/open', [target]];
  if (platform === 'win32') return ['rundll32.exe', ['url.dll,FileProtocolHandler', target]];
  return ['xdg-open', [target]];
}

export async function openLocal(target) {
  const [command, args] = openCommand(target);
  await new Promise((resolve, reject) => {
    const child = spawn(command, args, { shell: false, windowsHide: true, stdio: 'ignore' });
    child.once('error', reject);
    child.once('close', code => code === 0 ? resolve() : reject(Error('OPEN_FAILED')));
  });
}


const aliasPattern=/^[a-f0-9]{32}\.(docx|pdf|txt|md|xlsx|json)$/;
export async function saveExport(root, sid, name) {
  root=await realpath(root);
  if(!/^[a-f0-9]{12}$/.test(sid)||typeof name!=='string'||/[\\/\x00\r\n]/.test(name)||!/^.+\.(docx|pdf|txt|md|xlsx|json)$/i.test(name))throw Error('INVALID_EXPORT');
  const sessions=await realpath(join(root,'sessions'));
  const source=join(sessions,sid,'out',name), actual=await realpath(source);
  const rel=relative(sessions,actual);
  if(actual!==source||isAbsolute(rel)||rel==='..'||rel.startsWith('..'+sep)||!(await lstat(source)).isFile())throw Error('INVALID_EXPORT');
  const folder=join(root,'exports');await mkdir(folder,{recursive:true,mode:0o700});
  if(await realpath(folder)!==folder)throw Error('INVALID_EXPORT');
  const alias=randomBytes(16).toString('hex')+'.'+name.split('.').pop().toLowerCase();
  const target=join(folder,alias);await copyFile(source,target,constants.COPYFILE_EXCL);await chmod(target,0o600);
  return {alias,path:target,name};
}
export async function openExport(root,alias) {
  root=await realpath(root);
  if(typeof alias!=='string'||!aliasPattern.test(alias))throw Error('INVALID_EXPORT');
  const target=join(root,'exports',alias);
  if(await realpath(target)!==target||!(await lstat(target)).isFile())throw Error('INVALID_EXPORT');
  await openLocal(target);
  return {opened:true};
}

export function createNativeExports(root,{open=openLocal,homeDirectory=homedir(),readDirectory=readdir}={}) {
  let directory=null;
  let shortcuts;
  const records=new Map();
  const checkedDirectory=async path=>{
    if(await realpath(path)!==path||!(await lstat(path)).isDirectory())throw Error('INVALID_DIRECTORY');
    return path;
  };
  const status=async()=>({selected:Boolean(directory),path:directory||join(await realpath(root),'exports')});
  const savedRecord=async alias=>{
    if(typeof alias!=='string'||!aliasPattern.test(alias)||!records.has(alias))throw Error('INVALID_EXPORT');
    const record=records.get(alias);
    if(await realpath(record.path)!==record.path||!(await lstat(record.path)).isFile())throw Error('INVALID_EXPORT');
    return record;
  };
  return {
    status,
    async listDirectories(path,offset=0){
      if(!Number.isInteger(offset)||offset<0||offset>1000000)throw Error('INVALID_DIRECTORY');
      if(!shortcuts){
        shortcuts=(async()=>{
          const candidates=[['下载',join(homeDirectory,'Downloads')],['桌面',join(homeDirectory,'Desktop')],
            ['文稿',join(homeDirectory,'Documents')],['用户目录',homeDirectory],
            ...(process.platform==='darwin'?[['磁盘','/Volumes']]:[]),['本机',parse(homeDirectory).root]];
          const choices=[];
          for(const [label,target] of candidates){
            try{const actual=await realpath(target);await checkedDirectory(actual);choices.push({label,path:actual});}catch{/* Unavailable shortcuts are omitted. */}
          }
          return choices;
        })();
      }
      const locations=await shortcuts;
      const target=path===undefined?(directory||locations.find(item=>item.label==='下载')?.path||homeDirectory):path;
      const list=async target=>{
        if(typeof target!=='string'||!isAbsolute(target)||/[\x00\r\n]/.test(target))throw Error('INVALID_DIRECTORY');
        const actual=await realpath(target);await checkedDirectory(actual);
        const navigation={path:actual,parent:dirname(actual)===actual?null:dirname(actual),shortcuts:locations,
          drives:process.platform==='win32'?Array.from({length:26},(_,i)=>String.fromCharCode(65+i)+':\\'):[]};
        // Folder names only, one level at a time; never return file names or contents.
        let entries;
        try{entries=await readDirectory(actual,{withFileTypes:true});}
        catch(error){
          if(!['EACCES','EPERM'].includes(error.code))throw error;
          return {...navigation,unavailable:true,writable:false,entries:[],offset:0,next_offset:null};
        }
        const folders=entries
          .filter(entry=>entry.isDirectory()&&!entry.name.startsWith('.')&&!/[\x00\r\n]/.test(entry.name))
          .sort((a,b)=>a.name.localeCompare(b.name,'zh',{numeric:true}));
        let writable=true;try{await access(actual,constants.W_OK);}catch{writable=false;}
        return {...navigation,writable,
          entries:folders.slice(offset,offset+100).map(entry=>({name:entry.name,path:join(actual,entry.name)})),
          offset,next_offset:offset+100<folders.length?offset+100:null};
      };
      if(path!==undefined)return list(target);
      // A desktop process can stat Downloads but still lack permission to read it.
      // Start in a readable location without changing the saved destination.
      let unavailable;
      for(const candidate of new Set([target,homeDirectory,parse(homeDirectory).root])){
        try{
          const view=await list(candidate);
          if(!view.unavailable)return {...view,...(candidate!==target?{fallback:true}:{})};
          unavailable ||= view;
        }catch(error){if(!['ENOENT','ENOTDIR','EACCES','EPERM'].includes(error.code))throw error;}
      }
      if(unavailable)return unavailable;
      throw Error('INVALID_DIRECTORY');
    },
    async setDirectory(path){
      if(typeof path!=='string'||!isAbsolute(path)||/[\x00\r\n]/.test(path))throw Error('INVALID_DIRECTORY');
      const actual=await realpath(path);await checkedDirectory(actual);await access(actual,constants.W_OK);
      directory=actual;return status();
    },
    async reset(){directory=null;return status();},
    async save(sid,name){
      let result;const selectedDirectory=directory;
      if(!selectedDirectory)result=await saveExport(root,sid,name);
      else{
        // Validate the existing completed output with the same strict boundary as the default save.
        const actualRoot=await realpath(root),sessions=await realpath(join(actualRoot,'sessions'));
        if(!/^[a-f0-9]{12}$/.test(sid)||typeof name!=='string'||/[\\/\x00\r\n]/.test(name)||!/^.+\.(docx|pdf|txt|md|xlsx|json)$/i.test(name))throw Error('INVALID_EXPORT');
        const source=join(sessions,sid,'out',name);
        if(await realpath(source)!==source||!(await lstat(source)).isFile())throw Error('INVALID_EXPORT');
        const folder=await checkedDirectory(selectedDirectory),extension=extname(name),stem=basename(name,extension);
        let target;
        for(let index=0;index<1000;index++){
          target=join(folder,index?stem+' ('+index+')'+extension:name);
          try{await copyFile(source,target,constants.COPYFILE_EXCL);break;}
          catch(error){if(error.code!=='EEXIST'||index===999)throw error;target=null;}
        }
        await chmod(target,0o600);
        result={alias:randomBytes(16).toString('hex')+extension.toLowerCase(),path:target,name:basename(target)};
      }
      result.folder=dirname(result.path);records.set(result.alias,result);return result;
    },
    async open(alias){
      if(!records.has(alias))return openExport(root,alias);
      await open((await savedRecord(alias)).path);return {opened:true};
    },
    async reveal(alias){await open(dirname((await savedRecord(alias)).path));return {opened:true};},
  };
}


export function validNativeExportCommand(command) {
  if(!command || typeof command!=='object' || Array.isArray(command))return false;
  const keys=Object.keys(command).sort().join(',');
  if(['directory-status','reset-directory'].includes(command.action))return keys==='action';
  if(command.action==='list-directories')return ['action','action,directory','action,directory,offset'].includes(keys)
    && (command.directory===undefined || typeof command.directory==='string' && command.directory.length<=2048)
    && (command.offset===undefined || Number.isInteger(command.offset)&&command.offset>=0&&command.offset<=1000000);
  if(command.action==='set-directory')return keys==='action,directory'&&typeof command.directory==='string'&&command.directory.length<=2048;
  if(['open','reveal'].includes(command.action))return keys==='action,alias'&&typeof command.alias==='string'&&aliasPattern.test(command.alias);
  return command.action==='save'&&keys==='action,name,sid'&&typeof command.sid==='string'&&/^[a-f0-9]{12}$/.test(command.sid)
    &&typeof command.name==='string'&&command.name.length<=1024&&!/[\\/\x00\r\n]/.test(command.name)&&/^.+\.(docx|pdf|txt|md|xlsx|json)$/i.test(command.name);
}
export function runNativeExport(manager,command) {
  if(!validNativeExportCommand(command))throw Error('INVALID_EXPORT_COMMAND');
  switch(command.action){
    case 'directory-status':return manager.status();
    case 'list-directories':return manager.listDirectories(command.directory,command.offset);
    case 'set-directory':return manager.setDirectory(command.directory);
    case 'reset-directory':return manager.reset();
    case 'save':return manager.save(command.sid,command.name);
    case 'open':return manager.open(command.alias);
    case 'reveal':return manager.reveal(command.alias);
  }
}
