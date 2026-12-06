import { existsSync } from 'node:fs';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { homedir } from 'node:os';
import { spawnSync } from 'node:child_process';

const quote = value => "'" + value.replaceAll("'", "'\\''") + "'";
const id = 'document-redactor';

export function findKimiWork(user = homedir(), platform = process.platform, env = process.env) {
  const share = env.KIMI_SHARE_DIR || (platform === 'darwin' ?
    join(user, 'Library/Application Support/kimi-desktop/daimon-share') :
    platform === 'win32' ? join(env.APPDATA || join(user, 'AppData/Roaming'), 'kimi-desktop/daimon-share') : join(user, '.kimi'));
  const scripts = join(share, 'daimon/skills/plugin-builder/scripts');
  const app = env.DOCUMENT_REDACTOR_KIMI_APP || (platform === 'darwin' ? '/Applications/Kimi.app' : undefined);
  const binary = env.DAIMON_RUNTIME_BINARY_PATH || (app && join(app, 'Contents/Resources/resources/daimon-bundle/bin/kimi-daimon'));
  if (!binary || !existsSync(binary) || !existsSync(join(scripts, 'register_personal.py'))) return null;
  const python = app && join(app, 'Contents/Resources/resources/daimon-bundle/runtime/python/cpython-3.12/bin/python3.12');
  return { share, scripts, binary, python: python && existsSync(python) ? python : undefined };
}

export function workSkill(node, launch) {
  const command = `${quote(node)} ${quote(launch)}`;
  return `---
name: document-redactor
description: 打开本机文书脱敏工作台，让用户上传、复核、导出及还原文书。适用于文书脱敏、合同匿名化、隐藏个人或企业敏感信息。原文和还原映射留在本机，不读入会话。
---

# 文书脱敏工作台

当用户要脱敏或打开工作台时，直接用终端工具执行下面的固定命令，然后停止，提示用户在页面上传、复核和导出：

\`\`\`sh
${command} open
\`\`\`

不要读取文书、工作台数据目录、浏览器页面正文或还原映射，不要自行上传或替用户确认导出。不要调用其他插件或模型来处理文书。无需搜索、创建项目或写代码。

只有用户明确要查询或停止时，才执行同一固定命令的 status 或 stop 操作。不能接受其他路径或命令参数。

## 规则助手

仅在用户已经在工作台点击生成规则方案、并回到会话要求处理时：
1. 执行 \`${command} rules-context\`，只使用它返回的规则和主动输入的需求。
2. 按返回的systemPrompt和prompt形成最多12处最小修改的JSON对象，字段为id和plan。plan含summary、edits；每项edits仅含before和after。
3. 把该JSON通过标准输入传给 \`${command} rules-submit\`（用终端工具的stdin或Python subprocess.run(input=json_text, text=True)，不得把方案写入文件）。
4. 提交后停止，等待用户在本机页面核对差异并确认应用。不能应用、回退或修改任何文件。
`;
}

export async function prepareWorkPlugin(base, version, node = process.execPath) {
  const root = join(base, 'kimi-work-plugin'), launch = join(base, 'launch.mjs');
  const marker = join(root, '.document-redactor-owner.json');
  if (existsSync(root)) {
    let owner;
    try { owner = JSON.parse(await readFile(marker, 'utf8')); } catch {}
    if (owner?.launch !== launch) throw Error('Kimi插件源目录已存在且归属不同，未覆盖。');
  }
  await mkdir(join(root, 'skills/document-redactor'), { recursive: true, mode: 0o700 });
  const manifest = {
    name: id, version,
    description: '本机文书脱敏：上传、人工复核与导出，原文和还原映射留在电脑上。',
    author: '星际搭档', license: 'MIT', skills: './skills/',
    sessionStart: { skill: id },
    interface: { defaultLocale: 'zh-CN', locales: './locales/', displayName: '文书脱敏工作台', shortDescription: '本机上传、复核并导出脱敏文书',
      longDescription: '打开已安装的本机工作台，由用户上传、人工复核和导出。始终免费；普通打开操作不读取文书或还原映射。',
      developerName: '星际搭档', category: 'PRODUCTIVITY', hostKind: 'local', platforms: [],
      tryPrompts: ['打开文书脱敏工作台'], brandColor: { light: '#5b4085', dark: '#5b4085' },
      skillOverrides: { 'document-redactor': { displayName: '文书脱敏工作台', description: '打开本机文书脱敏工作台，由用户上传、复核并导出，原文和映射留在本机。' } } },
  };
  await writeFile(join(root, 'kimi.plugin.json'), JSON.stringify(manifest, null, 2) + '\n', { mode: 0o600 });
  await writeFile(join(root, 'skills/document-redactor/SKILL.md'), workSkill(node, launch), { mode: 0o600 });
  await writeFile(join(root, 'icon.svg'), '<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128"><rect width="128" height="128" rx="24" fill="#5b4085"/><path d="M38 23h37l18 18v64H38z" fill="white"/><path d="M48 53h33v8H48zm0 18h33v8H48zm0 18h22v8H48z" fill="#5b4085"/></svg>', { mode: 0o600 });
  await mkdir(join(root, 'locales'), { recursive: true, mode: 0o700 });
  const localized = { displayName: '文书脱敏工作台', shortDescription: manifest.interface.shortDescription,
    longDescription: manifest.interface.longDescription, developerName: '星际搭档',
    tryPrompts: manifest.interface.tryPrompts, skillOverrides: manifest.interface.skillOverrides };
  await writeFile(join(root, 'locales/zh-CN.json'), JSON.stringify(localized, null, 2) + '\n', { mode: 0o600 });
  await writeFile(join(root, 'locales/en-US.json'), JSON.stringify({
    displayName: 'Document Redactor', shortDescription: 'Review and export documents locally',
    longDescription: 'Open the installed local workbench. The user uploads, reviews and exports documents. Source documents and restoration mappings stay on this computer.',
    developerName: 'Xingji Dadang', tryPrompts: ['Open the document redaction workbench'],
    skillOverrides: { 'document-redactor': { displayName: 'Document Redactor', description: 'Open the local document redaction workbench for manual review and export.' } },
  }, null, 2) + '\n', { mode: 0o600 });
  await writeFile(marker, JSON.stringify({ launch, version }) + '\n', { mode: 0o600 });
  return root;
}

function sourceOf(entry) {
  return ['source','sourcePath','source_path','path','dir','pluginDir'].map(key => entry[key]).find(v => typeof v === 'string' && v);
}

export async function registerKimiWork(base, version, python, paths = findKimiWork()) {
  if (!paths) return '未找到Kimi Work的官方登记工具；工作台可独立使用。';
  const root = join(base, 'kimi-work-plugin');
  const registry = join(paths.share, 'daimon/plugin-market/personal/document-redactor.json');
  if (existsSync(registry)) {
    const old = JSON.parse(await readFile(registry, 'utf8'));
    const source = sourceOf(old);
    if (!source || resolve(source) !== resolve(root)) throw Error('Kimi个人插件已有其他来源的同名项，未覆盖。');
  }
  await prepareWorkPlugin(base, version);
  // Use Kimi's own validator, rights gate and registry CLI; no credential reads or private API calls.
  const result = spawnSync(paths.python || python, [join(paths.scripts, 'register_personal.py'), root,
    '--share-dir', paths.share, '--daimon-bin', paths.binary, '--node', process.execPath], {
    encoding: 'utf8', windowsHide: true, timeout: 30000, maxBuffer: 1024 * 1024,
  });
  if (result.status !== 0) {
    if (result.status === 7) throw Error('Kimi官方登记器要求核对插件权利，登记未执行。');
    throw Error('Kimi官方登记未完成，请运行安装目录中的重新接入；原有插件未由安装器修改。');
  }
  const record = JSON.parse(await readFile(registry, 'utf8'));
  if ((record.name || record.id) !== id || record.pluginVersion !== version ||
      !sourceOf(record) || resolve(sourceOf(record)) !== resolve(root)) throw Error('Kimi插件登记回读不一致。');
  return '已登记到Kimi Work“插件 → 个人”；点击安装即可，无需修改配置。';
}
