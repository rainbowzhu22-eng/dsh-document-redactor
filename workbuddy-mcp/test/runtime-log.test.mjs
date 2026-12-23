import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp, readFile, rm, stat} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {WorkBuddyRuntime} from '../runtime-adapter.mjs';
import {PACKAGE} from '../paths.mjs';
import {validateReady} from '../../001-contract-desensitizer/04-dsh-plugin/service.js';

test('released WorkBuddy launch keeps backend errors in a private file and reports the package version', async t => {
  const python=process.env.DSH_TEST_PYTHON;
  assert.ok(python, 'Set DSH_TEST_PYTHON to an existing prepared interpreter');
  const root=await mkdtemp(join(tmpdir(),'redactor-log-042-'));
  t.after(()=>rm(root,{recursive:true,force:true}));
  const abort=new AbortController();
  const child=new WorkBuddyRuntime(root).launch(python,abort.signal);
  try {
    const ready=await child.ready;
    assert.equal(validateReady(ready),ready.url);
    const health=await (await fetch(new URL('/health',ready.url))).json();
    const version=JSON.parse(await readFile(join(PACKAGE,'package.json'),'utf8')).version;
    assert.equal(health.version,version);
    const response=await fetch(new URL('/api/xlsx/export/aaaaaaaaaaaa',ready.url),{
      method:'POST',headers:{'content-type':'application/json','X-Local-Project':'1'},body:'{}',
    });
    assert.equal(response.status,404);
    assert.equal((await response.json()).code,'EXPORT_SESSION_EXPIRED');
    const events=(await readFile(join(root,'sessions/service-events.jsonl'),'utf8')).trim().split('\n').map(JSON.parse);
    assert.ok(events.some(x=>x.operation==='xlsx-export'&&x.status===404));
  } finally { await child.stop(); }
  const log=await readFile(join(root,'service.log'),'utf8');
  assert.match(log,/method=GET status=200/);
  assert.match(log,/method=POST status=404/);
  if(process.platform!=='win32')assert.equal((await stat(join(root,'service.log'))).mode&0o777,0o600);
});
