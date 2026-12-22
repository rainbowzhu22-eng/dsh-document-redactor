import test from 'node:test';
import assert from 'node:assert/strict';
import {makeRoute} from '../index.js';
import {validNativeExportCommand} from '../native-export.js';

const channel='a'.repeat(64);
const request=payload=>new Request('http://127.0.0.1/api/document.redactor',{
  method:'POST',headers:{'content-type':'application/json'},
  body:JSON.stringify({type:'client-request',method:'document.redactor',rpcId:'qa',payload}),
});
test('DSH native save is available only for a ready runtime with its own capability',async()=>{
  let stage='idle',calls=0;
  const route=makeRoute({snapshot:()=>({stage})},null,{nativeChannel:channel,nativeExports:{status:async()=>{calls++;return {selected:false,path:'/qa/exports'};}}});
  let result=await (await route.fetch(request({action:'native-capability'}))).json();
  assert.equal(result.result.ok,false);assert.equal(calls,0);
  stage='ready';result=await (await route.fetch(request({action:'native-capability'}))).json();
  assert.equal(result.result.value.channel,channel);
  result=await (await route.fetch(request({action:'native-export',command:{action:'directory-status'}}))).json();
  assert.equal(result.result.value.path,'/qa/exports');assert.equal(calls,1);
  const unavailable=makeRoute({snapshot:()=>({stage:'ready'})});
  assert.equal((await (await unavailable.fetch(request({action:'native-export',command:{action:'directory-status'}}))).json()).result.ok,false);
});
test('DSH command validation rejects malformed and extra fields before filesystem access',async()=>{
  let calls=0;
  const route=makeRoute({snapshot:()=>({stage:'ready'})},null,{nativeChannel:channel,nativeExports:{setDirectory:async()=>{calls++;}}});
  for(const command of [null,[],{action:'set-directory',directory:12},{action:'set-directory',directory:'/qa',shell:true},{action:'save',sid:'abcdef012345',name:'../original.txt'},{action:'list-directories',directory:'/qa',offset:-1}]){
    assert.equal(validNativeExportCommand(command),false);
    assert.equal((await route.fetch(request({action:'native-export',command}))).status,400);
  }
  assert.equal(calls,0);
  assert.equal(validNativeExportCommand({action:'save',sid:'abcdef012345',name:'sample.txt'}),true);
});
