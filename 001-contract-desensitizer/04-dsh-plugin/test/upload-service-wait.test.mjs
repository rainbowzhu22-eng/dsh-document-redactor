import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
const page = execFileSync('python3', ['-B', '-c',
  'import sys;from pathlib import Path;p=Path("release-prep/candidate-1.5.0");p=p if p.is_dir() else Path("package") if Path("package").is_dir() else Path(".");sys.path.insert(0,str(p/"core/scripts"));from contract_app_ui import build_upload_page;sys.stdout.buffer.write(build_upload_page())'],
  { cwd: root, encoding: 'utf8' });
const script = [...page.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x => x[1])
  .find(x => x.includes('async function requestUploadJSON'));
new vm.Script(script);
const helpers = script.slice(script.indexOf('async function requestUploadJSON'), script.indexOf('function rulesToken'));
const handler = script.slice(script.indexOf("document.getElementById('upload-form').addEventListener('submit'"), script.indexOf("recheckButton.addEventListener('click'"));
const polling = script.slice(script.lastIndexOf('setInterval(async function(){'), script.lastIndexOf('syncFileMode();'));
const sync = script.slice(script.indexOf('function syncBtn(){'), script.indexOf("Array.prototype.forEach.call(document.querySelectorAll('#mode-picker"));
const tick = () => new Promise(resolve => setImmediate(resolve));
const response = payload => ({ ok: true, json: async () => payload });

function fixture(network) {
  const requests = [], timers = new Map();
  let timerID = 0;
  const context = vm.createContext({
    AbortController, Promise,
    fetch: (url, options) => { requests.push({ url, options }); return network(url, options); },
    setTimeout(fn, milliseconds) { timers.set(++timerID, { fn, milliseconds }); return timerID; },
    clearTimeout(id) { timers.delete(id); }, setInterval(fn) { context.poll = fn; },
    document: { hidden: false, getElementById: () => ({ value: '', addEventListener: (_event, fn) => { context.submit = fn; } }) },
    fileInput: { files: [{ name: 'fictional.txt' }] }, modeInput: { value: 'redact' },
    policySelect: { value: 'keep' }, submitBtn: {}, recheckButton: {}, resultEl: {}, hint: {},
    LABEL: { redact: '进入左右对比 →' }, updatePolicyHelp() {},
    uploadInFlight: false, activeUploadAbort: null, healthCheckInFlight: false,
    healthFailures: 0, pendingRulesConfirmSha: null,
    FormData: class { append() {} }, location: {},
  });
  vm.runInContext(helpers + '\n' + sync + '\n' + handler + '\n' + polling, context);
  return { context, requests, timers,
    submit: () => context.submit({ preventDefault() {} }),
    expire(milliseconds) {
      const timer = [...timers.values()].find(x => x.milliseconds === milliseconds);
      assert.ok(timer, `missing ${milliseconds}ms deadline`); timer.fn();
    },
  };
}

test('hanging preflight ends within its deadline without sending a document', async () => {
  const f = fixture(() => new Promise(() => {}));
  const pending = f.submit();
  assert.match(f.context.resultEl.innerHTML, /文件尚未上传/);
  f.expire(3000); await pending;
  assert.deepEqual(f.requests.map(x => x.url), ['/health']);
  assert.equal(f.requests[0].options.signal.aborted, true);
  assert.equal(f.context.submitBtn.disabled, false);
  assert.match(f.context.resultEl.innerHTML, /当前没有发送合同内容/);
  assert.equal(f.timers.size, 0);
});

test('health deadline also covers a response body that never arrives', async () => {
  const f = fixture(() => Promise.resolve({ ok: true, json: () => new Promise(() => {}) }));
  const pending = f.submit(); await tick(); f.expire(3000); await pending;
  assert.equal(f.requests.length, 1);
  assert.match(f.context.resultEl.innerHTML, /当前没有发送合同内容/);
  assert.equal(f.timers.size, 0);
});

test('an upload timeout releases the UI and reports an uncertain outcome without retrying', async () => {
  const f = fixture(url => url === '/health' ? Promise.resolve(response({ service: 'contract_app_server' })) : new Promise(() => {}));
  const pending = f.submit(); await tick(); f.expire(120000); await pending;
  assert.deepEqual(f.requests.map(x => x.url), ['/health', '/api/upload']);
  assert.match(f.context.resultEl.innerHTML, /处理可能仍在继续/);
  assert.match(f.context.resultEl.innerHTML, /先查看历史记录/);
  assert.equal(f.context.submitBtn.disabled, false);
  assert.equal(f.requests[1].options.signal.aborted, true);
  assert.equal(f.timers.size, 0);
});

test('health monitoring interrupts the wait when the service stalls during an upload', async () => {
  let healthy = true;
  const f = fixture(url => url === '/health' && healthy ? Promise.resolve(response({ service: 'contract_app_server' })) : new Promise(() => {}));
  const pending = f.submit(); await tick(); healthy = false;
  const poll = f.context.poll(); f.expire(3000); await poll; await pending;
  assert.equal(f.requests.filter(x => x.url === '/api/upload').length, 1);
  assert.match(f.context.resultEl.innerHTML, /本地脱敏服务未响应/);
  assert.equal(f.context.recheckButton.hidden, false);
  assert.equal(f.context.uploadInFlight, false);
  assert.equal(f.timers.size, 0);
});

test('an in-flight upload cannot be resubmitted or enabled by changing form fields', async () => {
  const f = fixture(() => new Promise(() => {}));
  const pending = f.submit(); await f.submit(); f.context.syncBtn();
  assert.equal(f.requests.length, 1);
  assert.equal(f.context.submitBtn.disabled, true);
  f.expire(3000); await pending;
});

test('successful health and upload follow the existing redirect and clear deadlines', async () => {
  const f = fixture(url => Promise.resolve(response(url === '/health' ? { service: 'contract_app_server' } : { ok: true, redirect: '/review?sid=fictional' })));
  await f.submit();
  assert.equal(f.context.location.href, '/review?sid=fictional');
  assert.equal(f.timers.size, 0);
  assert.equal(f.context.activeUploadAbort, null);
});
