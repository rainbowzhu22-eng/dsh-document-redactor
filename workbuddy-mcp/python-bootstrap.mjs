import { readFileSync, createWriteStream } from 'node:fs';
import { mkdir, open, readFile, writeFile, rename, rm, lstat } from 'node:fs/promises';
import { join, posix } from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { Transform, Readable } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { setTimeout as delay } from 'node:timers/promises';
import { extract } from 'tar';
import { fetch, EnvHttpProxyAgent } from 'undici';

export const RELEASE = JSON.parse(readFileSync(new URL('./python-releases.json', import.meta.url), 'utf8'));
const run = promisify(execFile);
const OWNER = 'xingchen-workbuddy-document-redactor';
const failure = code => Object.assign(new Error(code), { code });
const absent = e => e.code === 'ENOENT';
const cancelled = signal => signal?.throwIfAborted();

export function selectAsset(platform = process.platform, arch = process.arch, release = RELEASE) {
  // Windows ARM uses the x64 interpreter under Windows' x64 emulation.
  const key = `${platform}-${platform === 'win32' && arch === 'arm64' ? 'x64' : arch}`;
  const asset = release.assets[key];
  if (!asset) throw failure('UNSUPPORTED_PLATFORM');
  if (!/^https:\/\//.test(asset.url) || !/^[a-f0-9]{64}$/.test(asset.sha256) ||
      !Number.isSafeInteger(asset.bytes) || asset.bytes < 1) throw failure('INVALID_PYTHON_RELEASE');
  return { ...asset, key, version: release.version, release: release.release };
}

export function pythonEnvironment(env = process.env) {
  const clean = { ...env, PYTHONNOUSERSITE: '1', PYTHONDONTWRITEBYTECODE: '1',
    PIP_ONLY_BINARY: ':all:', PIP_NO_BINARY: ':none:' };
  delete clean.PYTHONHOME;
  delete clean.PYTHONPATH;
  return clean;
}

export async function probePython(executable, version, signal) {
  try {
    const { stdout } = await run(executable, ['-I', '-c',
      `import sys, ssl, sqlite3, venv, ensurepip; assert sys.version_info[:3] == (${version.split('.').join(',')}); print('.'.join(map(str,sys.version_info[:3])))`],
    { signal, timeout: 10000, windowsHide: true, env: pythonEnvironment(), maxBuffer: 1024 });
    return stdout.trim() === version;
  } catch { cancelled(signal); return false; }
}

export async function downloadAsset(asset, destination, signal, progress = () => {}, fetcher) {
  const dispatcher = fetcher ? null : new EnvHttpProxyAgent();
  try {
    const response = await (fetcher || fetch)(asset.url, {
      signal: AbortSignal.any([...(signal ? [signal] : []), AbortSignal.timeout(180000)]),
      ...(dispatcher ? { dispatcher } : {}),
    });
    if (!response.ok || !response.body || (response.url && !response.url.startsWith('https://')))
      throw failure('PYTHON_DOWNLOAD_FAILED');
    const digest = createHash('sha256');
    let bytes = 0;
    const check = new Transform({ transform(chunk, _, done) {
      bytes += chunk.length;
      if (bytes > asset.bytes) return done(failure('PYTHON_SIZE_MISMATCH'));
      digest.update(chunk); progress(bytes, asset.bytes); done(null, chunk);
    } });
    await pipeline(Readable.fromWeb(response.body), check,
      createWriteStream(destination, { flags: 'wx', mode: 0o600 }), { signal });
    if (bytes !== asset.bytes || digest.digest('hex') !== asset.sha256)
      throw failure('PYTHON_CHECKSUM_MISMATCH');
  } catch (e) {
    cancelled(signal);
    throw failure(['PYTHON_CHECKSUM_MISMATCH', 'PYTHON_SIZE_MISMATCH'].includes(e.code) ? e.code : 'PYTHON_DOWNLOAD_FAILED');
  } finally { await dispatcher?.close(); }
}

export function validateArchiveEntry(path, entry) {
  const safe = p => typeof p === 'string' && !/[\\\0:]/.test(p) &&
    !p.startsWith('/') && !p.split('/').includes('..');
  if (!safe(path) || (path !== 'python' && !path.startsWith('python/')) ||
      !['File', 'Directory', 'SymbolicLink', 'Link'].includes(entry.type))
    throw failure('UNSAFE_PYTHON_ARCHIVE');
  if (entry.type === 'SymbolicLink' || entry.type === 'Link') {
    const link = entry.linkpath;
    if (typeof link !== 'string' || /[\\\0:]/.test(link) || link.startsWith('/'))
      throw failure('UNSAFE_PYTHON_ARCHIVE');
    const target = posix.normalize(entry.type === 'Link' ? link : posix.join(posix.dirname(path), link));
    if (target !== 'python' && !target.startsWith('python/')) throw failure('UNSAFE_PYTHON_ARCHIVE');
  }
  return true;
}

export async function extractPython(archive, destination, signal) {
  let entries = 0, bytes = 0;
  await extract({ file: archive, cwd: destination, strict: true, preservePaths: false,
    filter(path, entry) {
      cancelled(signal);
      if (++entries > 30000 || (bytes += Number(entry.size || 0)) > 512 * 1024 * 1024)
        throw failure('PYTHON_ARCHIVE_TOO_LARGE');
      return validateArchiveEntry(path.replace(/\/$/, ''), entry);
    } });
  cancelled(signal);
}

async function directory(path) {
  await mkdir(path, { recursive: true, mode: 0o700 });
  const s = await lstat(path);
  if (!s.isDirectory() || s.isSymbolicLink()) throw failure('UNSAFE_RUNTIME_DIRECTORY');
}

async function acquireLock(root, signal) {
  const path = join(root, 'install.lock');
  const token = randomUUID();
  const deadline = Date.now() + 240000;
  while (true) {
    cancelled(signal);
    try {
      const f = await open(path, 'wx', 0o600);
      try { await f.writeFile(JSON.stringify({ pid: process.pid, token })); } finally { await f.close(); }
      return async () => {
        try { if (JSON.parse(await readFile(path, 'utf8')).token === token) await rm(path); }
        catch (e) { if (!absent(e)) throw e; }
      };
    } catch (e) { if (e.code !== 'EEXIST') throw e; }
    let s, owner;
    try {
      s = await lstat(path);
      if (!s.isFile() || s.isSymbolicLink()) throw failure('UNSAFE_RUNTIME_LOCK');
      try { owner = JSON.parse(await readFile(path, 'utf8')); } catch (e) { if (absent(e)) continue; }
    } catch (e) { if (absent(e)) continue; throw e; }
    if (Number.isSafeInteger(owner?.pid) && owner.pid > 1) {
      try { process.kill(owner.pid, 0); }
      catch (e) { if (e.code === 'ESRCH') { await rm(path, { force: true }); continue; } }
    } else if (Date.now() - s.mtimeMs > 30000) { await rm(path, { force: true }); continue; }
    if (Date.now() >= deadline) throw failure('PYTHON_INSTALL_BUSY');
    await delay(150, undefined, { signal });
  }
}

// Tests inject transport/probe only; production never accepts URLs from MCP.
export async function ensurePython(root, { signal, onProgress = () => {}, platform, arch } = {}, deps = {}) {
  const asset = selectAsset(platform, arch, deps.release || RELEASE);
  const runtimeRoot = join(root, 'managed-python');
  await directory(runtimeRoot);
  const destination = join(runtimeRoot, `${asset.version}-${asset.release}-${asset.key}`);
  const executable = join(destination, asset.executable);
  const probe = deps.probe || probePython;
  const cached = async () => {
    try {
      const info = JSON.parse(await readFile(join(destination, 'installation.json'), 'utf8'));
      const s = await lstat(destination);
      return s.isDirectory() && !s.isSymbolicLink() && info.owner === OWNER &&
        info.sha256 === asset.sha256 && await probe(executable, asset.version, signal);
    } catch { cancelled(signal); return false; }
  };
  if (await cached()) { onProgress({ phase: 'ready', cached: true }); return executable; }
  onProgress({ phase: 'waiting' });
  const unlock = await acquireLock(runtimeRoot, signal);
  let stage;
  try {
    if (await cached()) { onProgress({ phase: 'ready', cached: true }); return executable; }
    stage = join(runtimeRoot, `.install-${randomUUID()}`);
    await mkdir(stage, { mode: 0o700 });
    const archive = join(stage, 'download.tar.gz');
    onProgress({ phase: 'downloading', received: 0, total: asset.bytes });
    await downloadAsset(asset, archive, signal,
      (received, total) => onProgress({ phase: 'downloading', received, total }), deps.fetcher);
    onProgress({ phase: 'extracting' });
    await extractPython(archive, stage, signal);
    await rm(archive);
    onProgress({ phase: 'validating' });
    if (!await probe(join(stage, asset.executable), asset.version, signal)) throw failure('PYTHON_VALIDATION_FAILED');
    cancelled(signal);
    await writeFile(join(stage, 'installation.json'), JSON.stringify({
      owner: OWNER, version: asset.version, release: asset.release, platform: asset.key, sha256: asset.sha256,
    }) + '\n', { mode: 0o600 });
    try {
      const s = await lstat(destination);
      const info = JSON.parse(await readFile(join(destination, 'installation.json'), 'utf8'));
      if (!s.isDirectory() || s.isSymbolicLink() || info.owner !== OWNER) throw failure('RUNTIME_CACHE_CONFLICT');
      await rm(destination, { recursive: true }); // Our invalid interpreter only; no project or venv data.
    } catch (e) { if (!absent(e)) throw e; }
    await rename(stage, destination); stage = null;
    onProgress({ phase: 'ready', cached: false });
    return executable;
  } finally {
    if (stage) await rm(stage, { recursive: true, force: true });
    await unlock();
  }
}
