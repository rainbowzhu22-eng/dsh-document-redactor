import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { captureDiagnostics, sanitizeDiagnostics } from './setup-diagnostics.mjs';
import { CONNECT_TIMEOUT_MS } from '../marketplace/prepare.mjs';

test('diagnostics redact URLs and credentials and use the existing connector timeout', () => {
  const text = sanitizeDiagnostics('https://user:fictional-password@example.invalid/?token=fictional-value ownerToken=fictional-token /tmp/task/private/log\nAuthorization: Bearer fictional-bearer\n\"ownerToken\":\"fictional-json\"', '/tmp/task/private');
  assert.ok(!text.includes('fictional')); assert.ok(!text.includes('/tmp/task'));
  assert.equal(CONNECT_TIMEOUT_MS, 120000);
});
test('failed setup retains a bounded environment tail and never serializes owner credentials', async t => {
  const root = await mkdtemp(join(tmpdir(), 'workbuddy-diagnostics-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const home = join(root, 'private'); await mkdir(join(home, 'workbench-data'), { recursive: true });
  await writeFile(join(home, 'workbench-state.json'), '{"ownerToken":"fictional-private-value"}');
  await writeFile(join(home, 'workbench-data/environment.log'), 'prefix\n'.repeat(200) + 'ERROR: fixture failure\n');
  const output = join(root, 'output'); await captureDiagnostics(output, home, '', Error('SETUP_FAILED'));
  const bytes = await readFile(join(output, 'diagnostics.json'), 'utf8'); const j = JSON.parse(bytes);
  assert.equal(j.ownerStatePresent, true); assert.ok(!bytes.includes('fictional-private-value'));
  assert.ok(j.environmentTail.includes('ERROR: fixture failure')); assert.ok(j.environmentTail.split('\n').length <= 100);
});
