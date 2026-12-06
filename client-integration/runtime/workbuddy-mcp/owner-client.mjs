import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { spawn } from 'node:child_process';
import { ADAPTER, HOME } from './paths.mjs';
import { VERSION } from './version.mjs';

export async function retirePreviousWorkbench(status, stateFile, stop = control) {
  if (status.adapterVersion === VERSION) return false;
  // A running preparation/export must be stopped through its own controller first.
  // The private state, live owner token and unchanged PID must agree before a signal.
  const before = JSON.parse(await readFile(stateFile, 'utf8'));
  if (!Number.isSafeInteger(before.pid) || before.pid < 2 || before.pid === process.pid)
    throw Error('INVALID_PREVIOUS_OWNER');
  await stop('stop', stateFile);
  const after = JSON.parse(await readFile(stateFile, 'utf8'));
  if (before.pid !== after.pid || before.origin !== after.origin || before.ownerToken !== after.ownerToken)
    throw Error('OWNER_CHANGED_DURING_UPGRADE');
  process.kill(before.pid, 'SIGTERM');
  for (let i = 0; i < 50; i++) {
    try { process.kill(before.pid, 0); }
    catch (error) { if (error.code === 'ESRCH') return true; throw error; }
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  throw Error('PREVIOUS_OWNER_DID_NOT_STOP');
}

export async function control(action, stateFile = join(HOME, 'workbench-state.json')) {
  const state = JSON.parse(await readFile(stateFile, 'utf8'));
  const url = new URL(state.origin);
  if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1' ||
      !/^[0-9a-f]{64}$/.test(state.ownerToken)) throw Error('INVALID_LOCAL_SERVICE');
  const response = await fetch(new URL('/owner', url), {
    method: 'POST', headers: { 'x-workbench-owner': state.ownerToken },
    body: JSON.stringify(typeof action === 'string' ? { action } : action), signal: AbortSignal.timeout(10000),
  });
  if (!response.ok) throw Error('LOCAL_CONTROL_FAILED');
  const value = await response.json();
  return value;
}

export async function connectWorkbench() {
  const stateFile = join(HOME, 'workbench-state.json');
  let status;
  try { status = await control('status'); } catch { /* No reachable owner yet. */ }
  if (status) {
    if (await retirePreviousWorkbench(status, stateFile)) status = null;
  }
  if (!status) {
    const child = spawn(process.execPath, [join(ADAPTER, 'run_local.mjs')], {
      detached: true, stdio: 'ignore', env: process.env,
    });
    child.unref();
    let ready = false;
    for (let attempt = 0; attempt < 50; attempt++) {
      try { const value = await control('status'); if (value.adapterVersion === VERSION) { ready = true; break; } }
      catch { await new Promise(resolve => setTimeout(resolve, 100)); }
    }
    if (!ready) throw Error('LOCAL_WORKBENCH_START_FAILED');
  }
  let state = await control('status');
  return {
    service: {
      snapshot: () => state,
      async stop() { state = await control('stop'); return state; },
    },
    async refresh() { state = await control('status'); },
    async open() { state = await control('open'); },
    async widget() { return control('ui-ticket'); },
    async rulesContext() { return control('rules-context'); },
    async submitRules(id, plan) { return control({ action: 'rules-submit', id, plan }); },
    async close() {},
  };
}
