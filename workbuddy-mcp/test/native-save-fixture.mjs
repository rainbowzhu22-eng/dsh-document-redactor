// Small page harness for exercising the production nested-frame save hook.
import {createServer} from 'node:http';
import {readFile,writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
const script=await readFile(new URL('../web/native-rules.js',import.meta.url));
const modules=process.env.REDACTOR_TEST_NODE_MODULES||fileURLToPath(new URL('../node_modules/',import.meta.url));
const react=await readFile(join(modules,'react/umd/react.production.min.js'));
const reactDom=await readFile(join(modules,'react-dom/umd/react-dom.production.min.js'));
const client=await readFile(new URL('../../001-contract-desensitizer/04-dsh-plugin/client.js',import.meta.url));
let offline=false;
const html=(response,body)=>{response.writeHead(200,{'content-type':'text/html;charset=utf-8'});response.end('<!doctype html><meta charset="utf-8"><style>html,body{margin:0;font:16px system-ui}iframe{display:block;border:0;width:100%;height:100vh}main{max-width:760px;margin:25px auto;padding:20px}a{display:inline-block;padding:10px;background:#514bff;color:#fff;border-radius:7px}</style>'+body);};
const server=createServer(async(request,response)=>{
 if(request.url==='/client')return html(response,`<div id="root"></div><script src="/react.js"></script><script src="/react-dom.js"></script><script>
 window.__ModuleLoader__={load(spec){const client=spec.factory(()=>React);const rpc=async payload=>{const r=await fetch('/api/document.redactor',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({payload})});return (await r.json()).result.value;};client.apply({slots:{inject(name,f){f();},register(options,Component){if(options.key==='document-redactor')ReactDOM.createRoot(document.getElementById('root')).render(React.createElement(Component,{rpc,controls:{toggleSidebar(){},back(){}}}));}},connection:{},layout:{toggleSidebar(){},selectPanel(){}}});}};
 </script><script src="/client.js"></script>`);
 if(['/react.js','/react-dom.js','/client.js'].includes(request.url)){response.setHeader('content-type','text/javascript;charset=utf-8');return response.end(request.url==='/react.js'?react:request.url==='/react-dom.js'?reactDom:client);}
 if(request.url==='/fixture-network'){let raw='';for await(const part of request)raw+=part;offline=JSON.parse(raw).offline;return response.end('{}');}
 if(request.url==='/api/document.redactor'){if(offline)return response.destroy();response.setHeader('content-type','application/json');return response.end(JSON.stringify({result:{ok:true,value:{stage:'ready',url:'http://127.0.0.1:'+server.address().port+'/document'}}}));}
 if(request.url==='/host')return html(response,'<iframe id="provider" src="/workbench"></iframe>');
 if(request.url==='/workbench')return html(response,'<script>window.failures=[];window.addEventListener("unhandledrejection",e=>window.failures.push(String(e.reason)));</script><iframe id="document" src="/document"></iframe><script src="/assets/native-rules.js"></script>');
 if(request.url==='/document')return html(response,'<main><h2>文书导出</h2><p>原文和预览区域</p><div id="result">脱敏完成：替换7处，跳过0处。</div><p><a href="/download/abcdef012345/sample_%E8%84%B1%E6%95%8F.docx">另存脱敏文书</a></p></main>');
 if(request.url==='/assets/native-rules.js'){response.writeHead(200,{'content-type':'text/javascript;charset=utf-8'});return response.end(script);}
 if(request.url==='/setup-status'){response.setHeader('content-type','application/json');return response.end('{"stage":"ready"}');}
 if(request.url==='/native-export'){
  let body='';for await(const chunk of request)body+=chunk;
  const command=JSON.parse(body);
  if(command.action==='open')return response.destroy(); // A real rejected fetch must be caught.
  response.setHeader('content-type','application/json');return response.end(JSON.stringify({alias:'a'.repeat(32)+'.docx',name:'sample_脱敏.docx'}));
 }
 response.writeHead(204);response.end();
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
await writeFile(process.argv[2],JSON.stringify({origin:'http://127.0.0.1:'+server.address().port,pid:process.pid}));
console.log('Native save page harness ready');
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>server.close(()=>process.exit(0)));
