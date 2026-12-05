import { mkdtemp, mkdir, readFile, realpath, rm, symlink } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, dirname, resolve } from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { CONNECT_TIMEOUT_MS } from '../marketplace/prepare.mjs';
import { captureDiagnostics } from './setup-diagnostics.mjs';
import { createInterface } from 'node:readline';
import assert from 'node:assert/strict';

const archive = resolve(process.argv[2]);
const artifactVersion = JSON.parse(await readFile(join(dirname(archive), 'BUILD.json'), 'utf8')).version;
const temp = await mkdtemp(join(tmpdir(), 'workbuddy-no-git-'));
const home = join(temp, 'private data');
const bin = join(temp, 'only-node'); await mkdir(bin);
const windows = process.platform === 'win32';
if (!windows) await symlink(process.execPath, join(bin, 'node'));
const npmCli = windows ? join(dirname(process.execPath), 'node_modules/npm/bin/npm-cli.js') :
  await realpath(join(dirname(process.execPath), 'npm'));
const env = { ...process.env, PATH: windows ? dirname(process.execPath) + ';' + join(process.env.SystemRoot, 'System32') : bin + ':/bin',
  DOCUMENT_REDACTOR_HOME: home, CODEBUDDY_HOST: 'workbuddy-desktop', npm_config_cache: join(temp, 'npm-cache') };
for (const key of ['DSH_HOME', 'DSH_REDACTOR_PYTHON', 'PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV']) delete env[key];
for (const command of ['git', 'python', 'python3']) assert.equal(spawnSync(command, ['--version'], { env }).error?.code, 'ENOENT', command + ' unexpectedly available');
let daemon, child;
let errors = '';
try {
  // npm installs the final TGZ and its bundled dependencies offline. PATH has no Git or Python.
  child = spawn(process.execPath, [npmCli, 'exec', '--yes', '--offline', '--package', archive, '--', 'workbuddy-document-redactor'],
    { env, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
  child.stderr.on('data', c => { if (errors.length < 8000) errors += c; });
  const pending = new Map(); let next = 0;
  child.once('exit', code => { for (const value of pending.values()) value.reject(Error('MCP_EXIT_' + code + ': ' + errors)); });
  const lines = createInterface({ input: child.stdout });
  lines.on('line', line => { const msg = JSON.parse(line); pending.get(msg.id)?.accept(msg); pending.delete(msg.id); });
  const call = (method, params = {}) => new Promise((accept, reject) => {
    const id = ++next;
    const timer = setTimeout(() => reject(Error('MCP_TIMEOUT: ' + method)), CONNECT_TIMEOUT_MS);
    pending.set(id, { accept: value => { clearTimeout(timer); value.error ? reject(Error(JSON.stringify(value.error))) : accept(value.result); }, reject: error => { clearTimeout(timer); reject(error); } });
    child.stdin.write(JSON.stringify({ jsonrpc: '2.0', id, method, params }) + '\n');
  });
  const initialized = await call('initialize', { protocolVersion: '2025-11-25',
    capabilities: { extensions: { 'io.modelcontextprotocol/ui': {} } }, clientInfo: { name: 'package-smoke', version: '1' } });
  assert.equal(initialized.serverInfo.version, artifactVersion);
  child.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n');
  const tools = await call('tools/list'); assert.equal(tools.tools.length, 5);
  assert.equal(tools.tools[0]._meta.workbuddy.ui.launchSurface, 'panel');
  const resources = await call('resources/list'); assert.equal(resources.resources.length, 1);
  assert.match(resources.resources[0].uri, /^ui:\/\//);
  assert.equal((await call('tools/call', { name: 'redaction_status', arguments: {} })).isError, undefined);
  // Status/list do not trigger downloads. UI resource reads are reserved for the approved cold-start integration.
  const state = JSON.parse(await readFile(join(home, 'workbench-state.json'), 'utf8'));
  daemon = state.pid;
  child.stdin.end();
  const code = await new Promise(resolve => child.once('exit', resolve)); assert.equal(code, 0, errors);
  console.log(JSON.stringify({ pass: true, install: 'npm exec --offline final TGZ', gitOnPath: false,
    pythonOnPath: false, tools: 5, surface: 'panel', setupDownloaded: false }));
} catch (error) {
  if (process.argv[3]) await captureDiagnostics(resolve(process.argv[3]), home, errors, error);
  throw error;
} finally {
  child?.stdin.end();
  if (child && child.exitCode === null) child.kill();
  if (!daemon) { try { daemon = JSON.parse(await readFile(join(home, 'workbench-state.json'), 'utf8')).pid; } catch {} }
  if (Number.isSafeInteger(daemon) && daemon > 1) {
    try { process.kill(daemon, 'SIGTERM'); } catch (e) { if (e.code !== 'ESRCH') throw e; }
    let stopped = false;
    for (let i = 0; i < 50; i++) {
      try { process.kill(daemon, 0); await new Promise(r => setTimeout(r, 100)); }
      catch (e) { if (e.code === 'ESRCH') { stopped = true; break; } throw e; }
    }
    if (!stopped) throw Error('OWNED_DAEMON_DID_NOT_EXIT');
  }
  await rm(temp, { recursive: true, force: true, maxRetries: 8, retryDelay: 200 });
}
