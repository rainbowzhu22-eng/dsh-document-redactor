import test from 'node:test';
import assert from 'node:assert/strict';
import {runInNewContext} from 'node:vm';
import {APP_URI, LEGACY_APP_V4_URI, appResource} from '../widget-resource.mjs';
import {VERSION} from '../version.mjs';
import {dispatch} from '../workbench-mcp.mjs';

const origin='http://127.0.0.1:62100';
function mount() {
  const events={},sent=[],timers=new Map();let timerId=0;
  const parent={postMessage(message){sent.push(message);}};
  const element=()=>({hidden:false,disabled:false,textContent:'',events:{},addEventListener(name,fn){this.events[name]=fn;}});
  const frame={...element(),contentWindow:{}},status=element(),message=element(),retry=element();
  const nodes={status,message,retry};
  const html=appResource({origin}).contents[0].text;
  runInNewContext(html.match(/<script>([\s\S]*?)<\/script>/)[1],{
    parent,window:{parent,addEventListener(name,fn){events[name]=fn;}},
    document:{querySelector(){return frame;},getElementById(id){return nodes[id];}},URL,
    setTimeout(fn){timers.set(++timerId,fn);return timerId;},clearTimeout(id){timers.delete(id);},
  });
  const receive=(id,result)=>events.message({source:parent,data:{id,result}});
  return {events,sent,timers,parent,frame,status,message,retry,receive};
}

test('new opens use a new UI resource while legacy resource reads keep their identity',async()=>{
  assert.equal(APP_URI,'ui://document-redactor/workbench-v5');
  const previous=appResource({origin},LEGACY_APP_V4_URI).contents[0];
  assert.equal(previous.uri,'ui://document-redactor/workbench-v4');
  assert.equal(previous.text.includes('/ticket/'),false);
  const retained=await dispatch({widget:async()=>({origin})},{jsonrpc:'2.0',id:1,method:'resources/read',params:{uri:LEGACY_APP_V4_URI}},true);
  assert.equal(retained.contents[0].uri,LEGACY_APP_V4_URI);
  const m=mount();assert.equal(m.sent[0].params.appInfo.version,VERSION);
});

test('a timed out mount can reconnect through the same host without a model turn',()=>{
  const m=mount();m.timers.values().next().value();
  assert.equal(m.retry.hidden,false);assert.equal(m.retry.disabled,false);
  m.retry.events.click();assert.equal(m.sent.at(-1).method,'ui/initialize');
  m.receive('redactor-ui-init',{});
  assert.equal(m.sent.at(-1).method,'resources/read');
  m.receive('redactor-access',{contents:[{text:JSON.stringify({url:origin+'/ticket/'+'a'.repeat(64)})}]});
  assert.equal(m.frame.src,origin+'/ticket/'+'a'.repeat(64));
  m.events.message({source:m.frame.contentWindow,origin,data:{type:'redactor-local-ready'}});
  assert.equal(m.status.hidden,true);assert.equal(m.timers.size,0);
});

test('invalid access is rejected and retry asks for a new ticket without changing permissions',()=>{
  const m=mount();m.receive('redactor-ui-init',{});
  m.receive('redactor-access',{contents:[{text:JSON.stringify({url:'https://example.invalid/ticket/'+'a'.repeat(64)})}]});
  assert.equal(m.frame.src,undefined);assert.equal(m.retry.hidden,false);
  const before=m.sent.length;m.retry.events.click();
  assert.equal(m.sent.length,before+1);assert.equal(m.sent.at(-1).method,'resources/read');
  assert.deepEqual(Object.keys(m.sent.at(-1).params),['uri']);
});

test('messages from another window and ready messages from another origin are ignored',()=>{
  const m=mount();const before=m.sent.length;
  m.events.message({source:{},data:{id:'redactor-ui-init',result:{}}});
  assert.equal(m.sent.length,before);
  m.events.message({source:m.frame.contentWindow,origin:'https://example.invalid',data:{type:'redactor-local-ready'}});
  assert.equal(m.status.hidden,false);
});
