import { mkdtemp, mkdir, readFile, writeFile, realpath, rm, symlink, copyFile, readdir, stat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawn, spawnSync } from 'node:child_process';
import { createInterface } from 'node:readline';
import { createHash } from 'node:crypto';
import assert from 'node:assert/strict';
import { CONNECT_TIMEOUT_MS } from '../marketplace/prepare.mjs';
import { captureDiagnostics } from './setup-diagnostics.mjs';

const archive = resolve(process.argv[2]);
const output = resolve(process.argv[3]); await mkdir(output, { recursive: true });
const here = dirname(fileURLToPath(import.meta.url));
const temp = await mkdtemp(join(tmpdir(), 'workbuddy-native-cold-'));
const home = join(temp, 'private data');
const bin = join(temp, 'only-node'); await mkdir(bin);
const windows = process.platform === 'win32';
if (windows) await copyFile(process.execPath, join(bin, 'node.exe')); else await symlink(process.execPath, join(bin, 'node'));
const npmCli = windows ? join(dirname(process.execPath), 'node_modules/npm/bin/npm-cli.js') : await realpath(join(dirname(process.execPath), 'npm'));
const env = { ...process.env, PATH: windows ? bin + ';' + join(process.env.SystemRoot, 'System32') : bin + ':/bin',
  DOCUMENT_REDACTOR_HOME: home, CODEBUDDY_HOST: 'workbuddy-desktop', npm_config_cache: join(temp, 'npm-cache') };
for (const key of ['DSH_HOME', 'DSH_REDACTOR_PYTHON', 'PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV']) delete env[key];
for (const command of ['git', 'python', 'python3']) assert.equal(spawnSync(command, ['--version'], { env }).error?.code, 'ENOENT', command + ' unexpectedly available');
const report = { platform: process.platform, arch: process.arch,
  archiveSha256: createHash('sha256').update(await readFile(archive)).digest('hex'),
  gitOnPath: false, pythonOnPath: false, modelCalls: 0, realWorkBuddyUi: false };
let daemon, child, client, stderr = '';
const pause = ms => new Promise(r => setTimeout(r, ms));

async function stop() {
  try {
    if (!daemon) daemon = JSON.parse(await readFile(join(home, 'workbench-state.json'), 'utf8')).pid;
    const state = JSON.parse(await readFile(join(home, 'workbench-state.json'), 'utf8'));
    await fetch(state.origin + '/owner', { method: 'POST', headers: { 'x-workbench-owner': state.ownerToken }, body: '{"action":"stop"}', signal: AbortSignal.timeout(15000) });
  } catch {}
  if (child) { child.stdin.end(); await Promise.race([new Promise(r => child.once('exit', r)), pause(2000)]); if (child.exitCode === null) child.kill(); }
  if (Number.isSafeInteger(daemon) && daemon > 1) {
    try { process.kill(daemon, 'SIGTERM'); } catch (e) { if (e.code !== 'ESRCH') throw e; }
    let stopped = false;
    for (let i = 0; i < 50; i++) {
      try { process.kill(daemon, 0); await pause(100); }
      catch (e) { if (e.code !== 'ESRCH') throw e; stopped = true; break; }
    }
    if (!stopped) throw Error('OWNED_DAEMON_DID_NOT_EXIT');
  }
  daemon = null; child = null;
}

async function start() {
  child = spawn(process.execPath, [npmCli, 'exec', '--yes', '--offline', '--package', archive, '--', 'workbuddy-document-redactor'],
    { env, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
  stderr = ''; child.stderr.on('data', c => { if (stderr.length < 2000) stderr += c; });
  const pending = new Map(); let id = 0;
  createInterface({ input: child.stdout }).on('line', line => {
    const value = JSON.parse(line); pending.get(value.id)?.accept(value); pending.delete(value.id);
  });
  child.once('exit', code => { for (const p of pending.values()) p.reject(Error('MCP_EXIT_' + code)); });
  client = (method, params = {}) => new Promise((accept, reject) => {
    const requestId = ++id;
    const timer = setTimeout(() => reject(Error('MCP_TIMEOUT_' + method)), CONNECT_TIMEOUT_MS);
    pending.set(requestId, { accept: value => { clearTimeout(timer); value.error ? reject(Error('MCP_PROTOCOL_FAILED')) : accept(value.result); }, reject: error => { clearTimeout(timer); reject(error); } });
    child.stdin.write(JSON.stringify({ jsonrpc: '2.0', id: requestId, method, params }) + '\n');
  });
  await client('initialize', { protocolVersion: '2025-11-25', capabilities: { extensions: { 'io.modelcontextprotocol/ui': {} } }, clientInfo: { name: 'native-cold-integration', version: '1' } });
  child.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n');
  const resources = await client('resources/list');
  const ui = await client('resources/read', { uri: resources.resources[0].uri });
  assert.equal(ui.contents[0].mimeType, 'text/html;profile=mcp-app');
  const state = JSON.parse(await readFile(join(home, 'workbench-state.json'), 'utf8')); daemon = state.pid;
  const ticket = await fetch(state.url, { redirect: 'manual' });
  assert.equal(ticket.status, 303);
  const cookie = ticket.headers.get('set-cookie').split(';')[0];
  const deadline = Date.now() + 1200000;
  let last;
  while (true) {
    const r = await fetch(state.origin + '/setup-status', { headers: { cookie }, signal: AbortSignal.timeout(10000) });
    assert.equal(r.status, 200);
    const value = await r.json();
    const phase = value.setup?.phase || value.stage;
    if (phase !== last) { console.log(JSON.stringify({ preparation: phase })); last = phase; }
    if (value.stage === 'error') throw Error(value.setup?.code || 'PREPARATION_FAILED');
    if (value.stage === 'ready') return { origin: state.origin, cookie };
    if (Date.now() > deadline) throw Error('COLD_START_TIMEOUT');
    await pause(1000);
  }
}

try {
  const started = Date.now();
  const session = await start(); report.coldStartSeconds = Math.round((Date.now() - started) / 1000);
  const runtimeRoot = join(home, 'workbench-data');
  const installs = (await readdir(join(runtimeRoot, 'managed-python'))).filter(p => !p.startsWith('.'));
  assert.equal(installs.length, 1);
  const marker = join(runtimeRoot, 'managed-python', installs[0], 'installation.json');
  const first = await stat(marker);
  const python = join(runtimeRoot, 'environment', windows ? 'Scripts/python.exe' : 'bin/python');
  const docx = spawn(python, ['-I', join(here, 'docx-roundtrip.py')], { env, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
  let result = '', error = ''; docx.stdout.on('data', c => result += c); docx.stderr.on('data', c => { if (error.length < 2500) error += c; });
  docx.stdin.end(JSON.stringify({ ...session, source: join(here, 'fixtures/sample.docx'), output }));
  assert.equal(await new Promise(r => docx.once('exit', r)), 0, error);
  report.docx = JSON.parse(result);
  await stop();
  const warm = Date.now();
  const again = await start();
  assert.equal((await stat(marker)).mtimeMs, first.mtimeMs);
  const history = await fetch(again.origin + '/history', { headers: { cookie: again.cookie } });
  assert.ok((await history.text()).includes(report.docx.sid));
  report.warmStartSeconds = Math.round((Date.now() - warm) / 1000);
  report.cachedInterpreterReused = true; report.projectSurvivedRestart = true;
  report.pass = true;
} catch (error) {
  report.pass = false; report.error = /^[A-Z_]+$/.test(error.message) ? error.message : error.name;
  await captureDiagnostics(output, home, stderr, error);
  throw error;
} finally {
  await stop();
  report.ownedProcessesStopped = true;
  await writeFile(join(output, 'result.json'), JSON.stringify(report, null, 2) + '\n');
  if (report.pass) await rm(temp, { recursive: true, force: true });
  else console.error('Cold-start evidence retained in task-owned temporary directory; no daily data was changed.');
}
