import { readFile, writeFile, mkdir, lstat, cp, rename, rm, chmod } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { createHash, randomUUID } from 'node:crypto';
import { dirname, join, resolve, isAbsolute, delimiter } from 'node:path';
import { homedir } from 'node:os';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { spawnSync } from 'node:child_process';
import { findKimiWork, registerKimiWork } from './kimi-work.mjs';

export const VERSION = '0.1.1-beta.1';
export const SERVER = 'document-redactor';
const digest = data => createHash('sha256').update(data).digest('hex');
const sh = value => "'" + value.replaceAll("'", "'\\''") + "'";
const ps = value => "'" + value.replaceAll("'", "''") + "'";
export function baseDirectory(platform = process.platform, user = homedir(), env = process.env) {
  if (platform === 'darwin') return join(user, 'Library/Application Support/Document Redactor');
  if (platform === 'win32') return join(env.LOCALAPPDATA || join(user, 'AppData/Local'), 'Document Redactor');
  return join(env.XDG_DATA_HOME || join(user, '.local/share'), 'document-redactor');
}

export function findClient(name, env = process.env, user = homedir()) {
  const suffixes = process.platform === 'win32' ? ['.exe', '.cmd', ''] : [''];
  const folders = [...(env.PATH || '').split(delimiter), join(user, '.local/bin'),
    join(user, '.kimi-code/bin'), join(user, '.kimi/bin')];
  const candidates = folders.flatMap(folder => suffixes.map(suffix => join(folder, name + suffix)));
  if (name === 'codex' && process.platform === 'darwin') candidates.push(
    '/Applications/Codex.app/Contents/Resources/codex',
    '/Applications/ChatGPT.app/Contents/Resources/codex');
  for (const candidate of candidates) {
    if (!existsSync(candidate)) continue;
    // Launch npm's JS entry with Node directly on Windows, without cmd.exe / shell interpolation.
    if (candidate.endsWith('.cmd')) {
      const script = join(dirname(candidate), 'node_modules', name === 'codex' ?
        '@openai/codex/bin/codex.js' : '@moonshot-ai/kimi-code/dist/main.mjs');
      if (existsSync(script)) return [process.execPath, [script]];
      continue;
    }
    return [candidate, []];
  }
  return null;
}

function invoke(client, args, env = process.env) {
  return spawnSync(client[0], [...client[1], ...args], {
    env, encoding: 'utf8', timeout: 20000, maxBuffer: 1024 * 1024,
    shell: false, windowsHide: true,
  });
}

function ownedEntry(entry, launch) {
  return entry?.command === process.execPath && Array.isArray(entry.args) &&
    entry.args.length === 2 && entry.args[0] === launch && entry.args[1] === 'mcp';
}

export async function mergeKimi(path, entry, launch, remove = false) {
  await mkdir(dirname(path), { recursive: true, mode: 0o700 });
  const lock = path + '.document-redactor.lock';
  await writeFile(lock, String(process.pid), { flag: 'wx', mode: 0o600 });
  let temp;
  try {
    let before = '';
    try {
      if (!(await lstat(path)).isFile()) throw Error('KIMI_CONFIG_NOT_REGULAR');
      before = await readFile(path, 'utf8');
    } catch (error) { if (error.code !== 'ENOENT') throw error; }
    let config;
    try { config = before ? JSON.parse(before) : {}; }
    catch { throw Error('Kimi配置不是有效JSON，原文件未修改。'); }
    if (!config || typeof config !== 'object' || Array.isArray(config) ||
        (config.mcpServers !== undefined && (!config.mcpServers || typeof config.mcpServers !== 'object' || Array.isArray(config.mcpServers)))) {
      throw Error('Kimi配置结构无效，原文件未修改。');
    }
    const current = config.mcpServers?.[SERVER];
    if (current && !ownedEntry(current, launch)) throw Error('Kimi已有其他来源的document-redactor，未覆盖。');
    if (remove && !current) return 'absent';
    config.mcpServers ??= {};
    if (remove) delete config.mcpServers[SERVER]; else config.mcpServers[SERVER] = entry;
    const after = JSON.stringify(config, null, 2) + '\n';
    if (before === after) return 'unchanged';
    // Do not copy whole configuration into logs/backups: it can contain other services' secrets.
    temp = path + '.' + randomUUID() + '.tmp';
    await writeFile(temp, after, { flag: 'wx', mode: 0o600 });
    const latest = await readFile(path, 'utf8').catch(e => { if (e.code === 'ENOENT') return ''; throw e; });
    if (latest !== before) throw Error('配置被其他程序修改，请重新运行接入。');
    await rename(temp, path); temp = undefined;
    return remove ? 'removed' : 'configured';
  } finally {
    if (temp) await rm(temp, { force: true });
    await rm(lock, { force: true });
  }
}

export function configureCodex(client, launch, remove = false, env = process.env) {
  const get = invoke(client, ['mcp', 'get', SERVER, '--json'], env);
  let current;
  if (get.status === 0) {
    try { current = JSON.parse(get.stdout).transport; }
    catch { throw Error('无法识别Codex配置，未修改。'); }
    if (!ownedEntry(current, launch)) throw Error('Codex已有其他来源的document-redactor，未覆盖。');
  } else if (!/No MCP server named|not found/i.test(get.stderr || '')) {
    throw Error('无法读取Codex服务状态，未修改；请检查Codex CLI版本和配置。');
  }
  if (remove && !current) return 'absent';
  const result = invoke(client, remove ? ['mcp', 'remove', SERVER] :
    ['mcp', 'add', SERVER, '--', process.execPath, launch, 'mcp'], env);
  if (result.status !== 0) throw Error('Codex自动接入失败；其他服务和账号未由安装器改动。');
  const check = invoke(client, ['mcp', 'get', SERVER, '--json'], env);
  if (remove) {
    if (check.status === 0) throw Error('Codex移除结果未确认。');
  } else {
    if (check.status !== 0 || !ownedEntry(JSON.parse(check.stdout).transport, launch)) throw Error('Codex接入回读失败。');
  }
  return remove ? 'removed' : 'configured';
}

export async function verifyBundle(source) {
  const manifest = JSON.parse(await readFile(join(source, 'MANIFEST.json'), 'utf8'));
  if (manifest.version !== VERSION || !manifest.files) throw Error('安装清单版本不符。');
  for (const [name, expected] of Object.entries(manifest.files)) {
    if (isAbsolute(name) || name.split(/[\\/]/).some(p => p === '..')) throw Error('安装清单路径无效。');
    const path = join(source, name);
    if (!(await lstat(path)).isFile() || digest(await readFile(path)) !== expected) throw Error('安装文件校验失败：' + name);
  }
  return manifest;
}

export function detectPython() {
  for (const command of [process.env.DSH_REDACTOR_PYTHON, ...(process.platform === 'win32' ? ['python', 'python3'] :
    ['/opt/homebrew/bin/python3.12', '/usr/local/bin/python3.12', 'python3', '/usr/bin/python3'])].filter(Boolean)) {
    const result = spawnSync(command, ['-c', 'import sys; assert sys.version_info >= (3,9); print(sys.executable)'],
      { encoding: 'utf8', timeout: 8000, windowsHide: true });
    if (result.status === 0) return result.stdout.trim();
  }
  throw Error('未找到Python 3.9+。请安装Python（建议3.12）后重新双击安装。');
}

export async function connectClients(base, clients = ['auto'], options = {}) {
  const launch = join(base, 'launch.mjs');
  const entry = { command: process.execPath, args: [launch, 'mcp'] };
  const results = {};
  const codex = options.codex || findClient('codex');
  const kimi = options.kimi || findClient('kimi');
  const kimiWork = options.kimiWork || findKimiWork();
  const auto = clients.includes('auto');
  for (const name of ['codex', 'kimi', 'kimi-work']) {
    if (!auto && !clients.includes(name)) continue;
    try {
      if (name === 'kimi-work') {
        if (options.remove) {
          results[name] = '请在Kimi Work“插件 → 个人”卸载本插件；保留源目录和文书数据。';
        } else results[name] = await registerKimiWork(base, VERSION, detectPython(), kimiWork);
      } else if (name === 'codex') {
        if (!codex) { results.codex = '未找到Codex CLI，工作台已安装；安装CLI后双击“重新接入”。'; continue; }
        results.codex = configureCodex(codex, launch, options.remove, options.env);
      } else {
        if (!kimi && !options.kimiHome) { results.kimi = '未找到Kimi Code，工作台已安装；安装Kimi Code后双击“重新接入”。'; continue; }
        const version = kimi && invoke(kimi, ['--version'], options.env);
        if (version && version.status !== 0) throw Error('Kimi Code版本查询失败，未猜测配置目录。');
        const modern = !version || /(?:^|\s|v)2\./.test(version.stdout);
        const kimiHome = options.kimiHome || (modern ? process.env.KIMI_CODE_HOME : process.env.KIMI_HOME) ||
          join(homedir(), modern ? '.kimi-code' : '.kimi');
        results.kimi = await mergeKimi(join(kimiHome, 'mcp.json'), entry, launch, options.remove);
      }
    } catch (error) { results[name] = '需要处理：' + error.message; }
  }
  return results;
}

export async function install(source, base = baseDirectory(), clients = ['auto'], options = {}) {
  if (Number(process.versions.node.split('.')[0]) < 22) throw Error('需要Node.js 22+。');
  source = resolve(source); base = resolve(base);
  const manifest = await verifyBundle(source);
  const python = detectPython();
  await mkdir(base, { recursive: true, mode: 0o700 });
  const target = join(base, 'app-' + VERSION);
  if (existsSync(target)) {
    if (!(await lstat(target)).isDirectory()) throw Error('安装目标不是普通目录。');
    for (const [name, expected] of Object.entries(manifest.files).filter(([n]) => n.startsWith('app/'))) {
      const path = join(target, name.slice(4));
      if (!(await lstat(path)).isFile() || digest(await readFile(path)) !== expected) throw Error('同版本目录内容不一致，已保留；请使用新安装目录。');
    }
  } else {
    const staging = target + '.' + randomUUID() + '.tmp';
    try { await cp(join(source, 'app'), staging, { recursive: true, force: false, errorOnExist: true }); await rename(staging, target); }
    finally { await rm(staging, { recursive: true, force: true }); }
  }
  // The stable launcher keeps MCP configuration unchanged across future versioned engine upgrades.
  await writeFile(join(base, 'installation.json'), JSON.stringify({ version: VERSION, target, python, engine: manifest.engine_version }) + '\n', { mode: 0o600 });
  await writeFile(join(base, 'launch.mjs'),
    `import {readFile} from 'node:fs/promises';\nimport {dirname,join} from 'node:path';\nimport {fileURLToPath,pathToFileURL} from 'node:url';\nconst base=dirname(fileURLToPath(import.meta.url));\nconst state=JSON.parse(await readFile(join(base,'installation.json'),'utf8'));\nprocess.env.DOCUMENT_REDACTOR_PROFILE='universal';\nprocess.env.DOCUMENT_REDACTOR_HOME=join(base,'data');\nprocess.env.DSH_REDACTOR_PYTHON=state.python;\nawait import(pathToFileURL(join(state.target,'client-integration/launch.mjs')).href);\n`, { mode: 0o600 });
  for (const [name, action] of [['打开工作台', 'open'], ['重新接入', 'connect'], ['停止工作台', 'stop'], ['卸载接入', 'disconnect']]) {
    if (process.platform === 'win32') {
      await writeFile(join(base, name + '.ps1'), `& ${ps(process.execPath)} ${ps(join(base, 'launch.mjs'))} ${ps(action)}\r\nRead-Host '按回车关闭'\r\n`, { mode: 0o600 });
      await writeFile(join(base, name + '.cmd'), `@echo off\r\npowershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0${name}.ps1"\r\n`, { mode: 0o600 });
    } else {
      const path = join(base, name + '.command');
      await writeFile(path, `#!/bin/sh\n${sh(process.execPath)} ${sh(join(base, 'launch.mjs'))} ${sh(action)}\nprintf '\\n按回车关闭窗口'\nread answer\n`, { mode: 0o700 });
      await chmod(path, 0o700);
    }
  }
  const results = await connectClients(base, clients, options);
  await writeFile(join(base, '接入结果.txt'), Object.entries(results).map(([name, result]) => name + '：' + result).join('\n') +
    '\n请完全退出并重开客户端，或新建会话，再说“打开文书脱敏工作台”。\n不使用AI时可双击“打开工作台”。卸载接入保留文书、规则、映射及导出件。\n', { mode: 0o600 });
  return { base, version: VERSION, clients: results };
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  const value = flag => { const i = process.argv.indexOf(flag); return i < 0 ? undefined : process.argv[i + 1]; };
  try {
    const result = await install(dirname(fileURLToPath(import.meta.url)), value('--destination'),
      (value('--clients') || 'auto').split(','));
    console.log('文书脱敏工作台已安装：' + result.base);
    for (const [name, status] of Object.entries(result.clients)) console.log(name + '：' + status);
    console.log('请重开客户端会话，再说“打开文书脱敏工作台”。也可双击安装目录中的“打开工作台”。');
    if (process.argv.includes('--open')) {
      const child = spawnSync(process.execPath, [join(result.base, 'launch.mjs'), 'open'], { stdio: 'inherit', windowsHide: true });
      if (child.status !== 0) process.exitCode = 1;
    }
  } catch (error) { console.error('安装未完成：' + error.message); process.exitCode = 1; }
}
