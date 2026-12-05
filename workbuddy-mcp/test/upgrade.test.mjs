import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, writeFile, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { spawn } from 'node:child_process';
import { retirePreviousWorkbench } from '../owner-client.mjs';
import { VERSION } from '../version.mjs';

test('upgrade terminates only the stopped, unchanged previous owner and preserves project data', async t => {
  const root = await mkdtemp(join(tmpdir(), 'workbuddy-upgrade-'));
  const child = spawn(process.execPath, ['-e', 'setInterval(()=>{},1000)'], { stdio: 'ignore', windowsHide: true });
  t.after(async () => { if (child.exitCode === null) child.kill(); await rm(root, { recursive: true, force: true }); });
  const path = join(root, 'workbench-state.json');
  const state = { pid: child.pid, origin: 'http://127.0.0.1:12345', ownerToken: 'a'.repeat(64) };
  await writeFile(path, JSON.stringify(state)); await writeFile(join(root, 'original.docx'), 'keep');
  let stopped = false;
  assert.equal(await retirePreviousWorkbench({ adapterVersion: '0.4.2' }, path, async action => {
    assert.equal(action, 'stop'); stopped = true;
  }), true);
  assert.equal(stopped, true); assert.equal(await readFile(join(root, 'original.docx'), 'utf8'), 'keep');
});

test('same version is reused and an owner change prevents termination', async t => {
  assert.equal(await retirePreviousWorkbench({ adapterVersion: VERSION }, '/unused', () => assert.fail()), false);
  const root = await mkdtemp(join(tmpdir(), 'workbuddy-upgrade-race-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const path = join(root, 'state.json');
  await writeFile(path, JSON.stringify({ pid: 999999, origin: 'http://127.0.0.1:12345', ownerToken: 'a'.repeat(64) }));
  await assert.rejects(retirePreviousWorkbench({}, path, async () => {
    await writeFile(path, JSON.stringify({ pid: 999999, origin: 'http://127.0.0.1:12345', ownerToken: 'b'.repeat(64) }));
  }), /OWNER_CHANGED_DURING_UPGRADE/);
});
