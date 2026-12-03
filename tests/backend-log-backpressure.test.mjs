import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, writeFile, readFile, rm } from 'node:fs/promises';
import { writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { execFileSync } from 'node:child_process';

const project = fileURLToPath(new URL('../', import.meta.url));
const python = process.env.REDACTOR_TEST_PYTHON || 'python3';

async function scenario(relative) {
  const directory = await mkdtemp(join(tmpdir(), 'redactor-log-pressure-'));
  const marker = join(directory, 'start-log-pressure');
  const { LocalRuntime } = await import(pathToFileURL(join(resolve(project, relative), 'runtime.js')));
  let worker;
  try {
    // Test-only workload injection before the unchanged formal runtime entry.
    // No document or application source is patched, and only this child inherits it.
    await writeFile(join(directory, 'sitecustomize.py'), [
      'import threading, time, os',
      'def pressure():',
      ` while not os.path.isfile(${JSON.stringify(marker)}): time.sleep(.01)`,
      ' os.write(2, b"synthetic-log-pressure:" + b"x" * (2 * 1024 * 1024) + b"\\n")',
      'threading.Thread(target=pressure,daemon=True).start()',
    ].join('\n'));
    const previous = process.env.PYTHONPATH;
    process.env.PYTHONPATH = directory;
    try { worker = new LocalRuntime(directory).launch(python); }
    finally { previous === undefined ? delete process.env.PYTHONPATH : process.env.PYTHONPATH = previous; }
    const ready = await worker.ready;
    const state = JSON.parse(await readFile(join(directory, 'sessions/service-state.json'), 'utf8'));
    writeFileSync(marker, 'start');
    // Deliberately pause the owner's JS loop while a separate process probes HTTP.
    // This prevents a Node stderr.pipe() consumer from draining the Python pipe.
    const report = JSON.parse(execFileSync(python, ['-B', '-c', [
      'import time,http.client,json,os',
      'time.sleep(.4)',
      `port=${new URL(ready.url).port};pid=${state.pid}`,
      'result={"http":None,"upload":False}',
      'try:',
      ' connection=http.client.HTTPConnection("127.0.0.1",port,timeout=.7)',
      ' connection.request("GET","/health")',
      ' response=connection.getresponse();result["http"]=response.status;response.read();connection.close()',
      ' if result["http"]==200:',
      '  boundary="synthetic-boundary"',
      '  body="--synthetic-boundary\\r\\nContent-Disposition: form-data; name=\\"redaction_policy\\"\\r\\n\\r\\npreserve_transaction\\r\\n--synthetic-boundary\\r\\nContent-Disposition: form-data; name=\\"file\\"; filename=\\"synthetic.txt\\"\\r\\nContent-Type: text/plain\\r\\n\\r\\nfictional@example.test\\r\\n--synthetic-boundary--\\r\\n"',
      '  connection=http.client.HTTPConnection("127.0.0.1",port,timeout=2)',
      '  connection.request("POST","/api/upload",body.encode(),{"Content-Type":"multipart/form-data; boundary="+boundary})',
      '  response=connection.getresponse();result["upload"]=response.status==200 and json.loads(response.read())["ok"];connection.close()',
      'except Exception as error:result["error"]=type(error).__name__',
      'print(json.dumps(result))',
    ].join('\n')], { encoding: 'utf8', timeout: 6000 }));
    // Node's signal-0 probe is portable; do not use Python os.kill(pid, 0)
    // as a Windows liveness probe.
    try { process.kill(state.pid, 0); report.alive = true; }
    catch { report.alive = false; }
    const resumed = await fetch(new URL('/health', ready.url), { signal: AbortSignal.timeout(3000) });
    report.recovered = resumed.status === 200;
    const events = await readFile(join(directory, 'sessions/service-events.jsonl'), 'utf8').catch(() => '');
    report.uploadEvents = events.includes('body-reading');
    const log = await readFile(join(directory, 'service.log'), 'utf8');
    report.requestLogPreserved = log.includes('[app] method=GET status=200') &&
      (!report.upload || log.includes('[app] method=POST status=200'));
    return report;
  } finally {
    if (worker) { await worker.stop(); await worker.closed; }
    await rm(directory, { recursive: true, force: true });
  }
}

test('released dev.4 stalls HTTP while the owner cannot drain stderr, then recovers', async () => {
  const report = await scenario(process.env.REDACTOR_TEST_BASELINE_DIR || 'release-prep/release-1.5.0-dev.4/public-tree/001-contract-desensitizer/04-dsh-plugin');
  assert.equal(report.alive, true);
  assert.equal(report.http, null, JSON.stringify(report));
  assert.equal(report.uploadEvents, false);
  assert.equal(report.recovered, true);
  assert.equal(report.requestLogPreserved, true);
  console.log('baseline evidence:', JSON.stringify(report));
});

test('candidate serves health and uploads even while its owner cannot consume logs', async () => {
  const report = await scenario(process.env.REDACTOR_TEST_PACKAGE_DIR || 'release-prep/candidate-1.5.0');
  assert.equal(report.alive, true);
  assert.equal(report.http, 200, JSON.stringify(report));
  assert.equal(report.upload, true, JSON.stringify(report));
  assert.equal(report.uploadEvents, true);
  assert.equal(report.recovered, true);
  assert.equal(report.requestLogPreserved, true);
  console.log('corrected evidence:', JSON.stringify(report));
});
