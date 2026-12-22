import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile, readFile, readdir, rm, symlink, access } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { create } from 'tar';
import { createHash } from 'node:crypto';
import { selectAsset, pythonEnvironment, ensurePython, validateArchiveEntry } from '../python-bootstrap.mjs';
import { createWorkbench } from '../workbench-server.mjs';
import { stageRuntime } from '../marketplace/prepare.mjs';

async function fixture(t) {
  const root = await mkdtemp(join(tmpdir(), 'workbuddy-setup-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const source = join(root, 'source');
  await mkdir(join(source, 'python/bin'), { recursive: true });
  await writeFile(join(source, 'python/bin/python3.12'), 'fixture-python');
  const archive = join(root, 'fixture.tar.gz');
  await create({ file: archive, gzip: true, cwd: source }, ['python']);
  const bytes = await readFile(archive);
  const release = { version: '3.12.16', release: 'fixture', assets: { 'darwin-arm64': {
    url: 'https://fixture.invalid/python.tar.gz', sha256: createHash('sha256').update(bytes).digest('hex'),
    bytes: bytes.length, executable: 'python/bin/python3.12',
  } } };
  const options = { platform: 'darwin', arch: 'arm64' };
  const deps = { release, fetcher: async () => new Response(bytes),
    probe: async p => (await readFile(p, 'utf8')) === 'fixture-python' };
  return { root, source, bytes, release, options, deps, home: join(root, 'private-data') };
}
const missing = async p => assert.rejects(access(p), { code: 'ENOENT' });

test('platform selection covers both Macs and Windows, and isolates Python environment', () => {
  for (const [platform, arch, key] of [['darwin','arm64','darwin-arm64'], ['darwin','x64','darwin-x64'],
    ['win32','x64','win32-x64'], ['win32','arm64','win32-x64']])
    assert.equal(selectAsset(platform, arch).key, key);
  assert.throws(() => selectAsset('linux', 'x64'), { code: 'UNSUPPORTED_PLATFORM' });
  const env = pythonEnvironment({ PYTHONHOME: 'other', PYTHONPATH: 'other', KEEP: 'yes',
    PIP_ONLY_BINARY: ':none:', PIP_NO_BINARY: ':all:' });
  assert.equal(env.PYTHONHOME, undefined); assert.equal(env.PYTHONPATH, undefined); assert.equal(env.KEEP, 'yes');
  assert.equal(env.PIP_ONLY_BINARY, ':all:'); assert.equal(env.PIP_NO_BINARY, ':none:');
});

test('cold preparation serializes concurrent callers, clears a dead lock and reuses verified cache', async t => {
  const f = await fixture(t); let requests = 0;
  await mkdir(join(f.home, 'managed-python'), { recursive: true });
  await writeFile(join(f.home, 'managed-python/install.lock'), JSON.stringify({ pid: 999999, token: 'stale' }));
  f.deps.fetcher = async () => { requests++; return new Response(f.bytes); };
  const [a, b] = await Promise.all([ensurePython(f.home, f.options, f.deps), ensurePython(f.home, f.options, f.deps)]);
  assert.equal(a, b); assert.equal(requests, 1);
  assert.equal(await ensurePython(f.home, f.options, { ...f.deps, fetcher: () => { throw Error('offline'); } }), a);
  await missing(join(f.home, 'managed-python/install.lock'));
});

test('checksum and length failures publish no interpreter and can retry from the original archive', async t => {
  const f = await fixture(t);
  for (const bytes of [Buffer.alloc(f.bytes.length, 1), Buffer.concat([f.bytes, Buffer.from('extra')])]) {
    await assert.rejects(ensurePython(f.home, f.options, { ...f.deps, fetcher: async () => new Response(bytes) }),
      e => ['PYTHON_CHECKSUM_MISMATCH', 'PYTHON_SIZE_MISMATCH'].includes(e.code));
    assert.deepEqual(await readdir(join(f.home, 'managed-python')), []);
  }
  assert.equal(await readFile(await ensurePython(f.home, f.options, f.deps), 'utf8'), 'fixture-python');
});

test('cancelled download releases its lock, removes partial files and permits a clean retry', async t => {
  const f = await fixture(t); const abort = new AbortController();
  const fetcher = async () => new Response(new ReadableStream({
    start(controller) { controller.enqueue(f.bytes.subarray(0, 5)); }, cancel() {},
  }));
  await assert.rejects(ensurePython(f.home, { ...f.options, signal: abort.signal,
    onProgress: value => { if (value.received > 0) abort.abort(); } }, { ...f.deps, fetcher }));
  assert.deepEqual(await readdir(join(f.home, 'managed-python')), []);
  await ensurePython(f.home, f.options, f.deps);
});

test('archive path, link escape and special files are rejected before extraction', async t => {
  const file = { type: 'File' };
  for (const path of ['../escape', '/python/bin/x', 'python/../../escape', 'python\\escape', 'python/x:stream'])
    assert.throws(() => validateArchiveEntry(path, file), { code: 'UNSAFE_PYTHON_ARCHIVE' });
  for (const entry of [{ type: 'SymbolicLink', linkpath: '../../../escape' },
    { type: 'Link', linkpath: '../escape' }, { type: 'CharacterDevice' }])
    assert.throws(() => validateArchiveEntry('python/bin/python3.12', entry), { code: 'UNSAFE_PYTHON_ARCHIVE' });
  assert.equal(validateArchiveEntry('python/bin/python3', { type: 'SymbolicLink', linkpath: 'python3.12' }), true);
  if (process.platform !== 'win32') {
    const f = await fixture(t);
    await rm(join(f.source, 'python/bin/python3.12'));
    await symlink('../../../outside', join(f.source, 'python/bin/python3.12'));
    const archive = join(f.root, 'bad.tar.gz'); await create({ file: archive, gzip: true, cwd: f.source }, ['python']);
    const bytes = await readFile(archive); f.release.assets['darwin-arm64'].bytes = bytes.length;
    f.release.assets['darwin-arm64'].sha256 = createHash('sha256').update(bytes).digest('hex');
    await assert.rejects(ensurePython(f.home, f.options, { ...f.deps, fetcher: async () => new Response(bytes) }),
      { code: 'UNSAFE_PYTHON_ARCHIVE' });
    assert.deepEqual(await readdir(join(f.home, 'managed-python')), []);
  }
});

test('interpreter validation failure cannot become a cached success', async t => {
  const f = await fixture(t);
  await assert.rejects(ensurePython(f.home, f.options, { ...f.deps, probe: async () => false }),
    { code: 'PYTHON_VALIDATION_FAILED' });
  assert.deepEqual(await readdir(join(f.home, 'managed-python')), []);
  await ensurePython(f.home, f.options, f.deps);
});

test('unowned cache directory and existing project data are preserved on repair refusal', async t => {
  const f = await fixture(t);
  const dest = join(f.home, 'managed-python/3.12.16-fixture-darwin-arm64');
  await mkdir(dest, { recursive: true });
  await writeFile(join(dest, 'installation.json'), JSON.stringify({ owner: 'someone-else' }));
  await writeFile(join(f.home, 'original.docx'), 'keep-original');
  await assert.rejects(ensurePython(f.home, f.options, f.deps), { code: 'RUNTIME_CACHE_CONFLICT' });
  assert.equal(JSON.parse(await readFile(join(dest, 'installation.json'))).owner, 'someone-else');
  assert.equal(await readFile(join(f.home, 'original.docx'), 'utf8'), 'keep-original');
});

test('opening UI starts preparation once; progress and retry retain session and origin gates', async t => {
  const f = await fixture(t); await mkdir(f.home, { recursive: true }); let prepares = 0;
  const runtime = { root: f.home, setup: { phase: 'downloading', received: 5, total: 10 },
    async prepare(signal) { prepares++; await new Promise(resolve => signal.addEventListener('abort', resolve, { once: true })); throw Error('ABORTED'); } };
  const w = await createWorkbench({ runtime }); t.after(() => w.close());
  const call = (path, options = {}) => fetch(w.origin + path, options);
  assert.equal((await call('/setup-status')).status, 403);
  const opened = await call('/owner', { method: 'POST', headers: { 'x-workbench-owner': w.ownerToken }, body: '{"action":"ui-ticket"}' });
  assert.equal(opened.status, 200); assert.equal(prepares, 1);
  const ticket = (await opened.json()).url;
  const redirected = await fetch(ticket, { redirect: 'manual' });
  const cookie = redirected.headers.get('set-cookie').split(';')[0];
  const status = await call('/setup-status', { headers: { cookie } });
  assert.deepEqual(await status.json(), { stage: 'preparing', setup: runtime.setup });
  assert.equal((await call('/setup-retry', { method: 'POST', headers: { cookie, origin: 'https://other.invalid' } })).status, 403);
  assert.equal((await call('/setup-retry', { method: 'POST', headers: { cookie, origin: w.origin } })).status, 200);
  assert.equal(prepares, 1);
});

test('formal staging carries accepted engine bytes and fixed-version no-Git connector config', async t => {
  const f = await fixture(t); const staged = await stageRuntime(join(f.root, 'candidate'));
  const config = JSON.parse(await readFile(join(staged.connector, 'mcp.json'))).mcpServers['document-redactor'];
  assert.equal(config.command, 'npx');
  assert.deepEqual(config.args, ['--yes', `${staged.config.name}@${staged.config.version}`]);
  assert.equal(config.runtime.version, staged.config.engines.node);
  assert.equal(Object.keys(staged.baseline.files).length, 51);
  for (const name of ['native-export.js','native-save.js','core/scripts/contract_review_history.py'])
    assert.ok(staged.baseline.files[name], 'new required runtime member is pinned: '+name);
  for (const [name, digest] of Object.entries(staged.baseline.files))
    assert.equal(createHash('sha256').update(await readFile(join(staged.runtime, 'engine', name))).digest('hex'), digest);
  const pkg = JSON.parse(await readFile(join(staged.runtime, 'package.json')));
  assert.deepEqual(pkg.os, ['darwin', 'win32']); assert.equal(pkg.private, false);
  assert.deepEqual(pkg.bundleDependencies, ['tar', 'undici']);
  const readme = await readFile(join(staged.runtime, 'README.md'), 'utf8');
  assert.ok(readme.includes(staged.config.version)); assert.ok(!readme.includes('{{'));
  assert.ok(!readme.includes('validation.json'));
  assert.match(await readFile(join(staged.connector, 'skills/document-redaction/SKILL.md'), 'utf8'), new RegExp(staged.config.version.replaceAll('.', '\\.')));
});
