import { readFile, writeFile, mkdir, copyFile, cp, access } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { execFileSync } from 'node:child_process';

const adapter = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const repository = dirname(adapter);
export const CONNECT_TIMEOUT_MS = 120000;
const productFiles = ['paths.mjs', 'engine.mjs', 'workbench-mcp.mjs', 'widget-resource.mjs',
  'owner-client.mjs', 'run_local.mjs', 'workbench-server.mjs', 'platform-open.mjs',
  'runtime-adapter.mjs', 'rules-workbuddy.mjs', 'rules-broker.mjs', 'native-export.mjs',
  'serve_workbench.py', 'marketplace-mcp.mjs', 'python-bootstrap.mjs', 'python-releases.json',
  'version.mjs', 'package.json', 'web/index.html', 'web/workbench.js', 'web/native-rules.js'];
export const hash = bytes => createHash('sha256').update(bytes).digest('hex');

export async function stageRuntime(output) {
  const config = JSON.parse(await readFile(join(adapter, 'package.json'), 'utf8'));
  const baseline = JSON.parse(await readFile(join(adapter, 'engine-baseline.json'), 'utf8'));
  if (!/^\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?$/.test(config.version)) throw Error('INVALID_VERSION');
  const engine = join(repository, '001-contract-desensitizer/04-dsh-plugin');
  if (JSON.parse(await readFile(join(engine, 'package.json'), 'utf8')).version !== baseline.version)
    throw Error('ENGINE_VERSION_MISMATCH');
  const sourceHashes = {};
  // Read the shared engine from the worktree, fail if any of its accepted bytes changed.
  for (const [name, expected] of Object.entries(baseline.files)) {
    const value = await readFile(join(engine, name));
    if (hash(value) !== expected) throw Error('ENGINE_CHANGED: ' + name);
    sourceHashes['engine/' + name] = expected;
  }
  await mkdir(output, { recursive: false });
  const runtime = join(output, 'runtime');
  await mkdir(runtime);
  for (const name of Object.keys(baseline.files)) {
    const target = join(runtime, 'engine', name);
    await mkdir(dirname(target), { recursive: true });
    await copyFile(join(engine, name), target);
  }
  for (const name of productFiles) {
    const value = await readFile(join(adapter, name));
    sourceHashes['adapter/' + name] = hash(value);
    const target = join(runtime, 'adapter', name);
    await mkdir(dirname(target), { recursive: true });
    await writeFile(target, value);
  }
  const npmPackage = { ...config, private: false,
    bin: { 'workbuddy-document-redactor': 'adapter/marketplace-mcp.mjs' },
    os: ['darwin', 'win32'], files: ['adapter', 'engine', 'LICENSE', 'THIRD-PARTY-NOTICES.txt', 'README.md'],
    bundleDependencies: Object.keys(config.dependencies),
    repository: { type: 'git', url: 'https://github.com/rainbowzhu22-eng/dsh-document-redactor.git' } };
  delete npmPackage.scripts;
  await writeFile(join(runtime, 'package.json'), JSON.stringify(npmPackage, null, 2) + '\n');
  await copyFile(join(engine, 'LICENSE'), join(runtime, 'LICENSE'));
  await copyFile(join(adapter, 'THIRD-PARTY-NOTICES.txt'), join(runtime, 'THIRD-PARTY-NOTICES.txt'));
  const meta = JSON.parse(await readFile(join(adapter, 'marketplace/connector-meta.json'), 'utf8'));
  let readme = await readFile(join(adapter, 'marketplace/README.runtime.md'), 'utf8');
  for (const [name, value] of Object.entries({ VERSION: config.version, ENGINE_VERSION: baseline.version,
    MIN_WORKBUDDY: meta.minWorkbuddyVersion })) {
    if (typeof value !== 'string' || !value) throw Error('MISSING_RUNTIME_README_BASELINE');
    readme = readme.replaceAll('{{' + name + '}}', value);
  }
  if (/\{\{[^}]+\}\}/.test(readme)) throw Error('UNRESOLVED_RUNTIME_README_BASELINE');
  await writeFile(join(runtime, 'README.md'), readme);
  sourceHashes['README.md'] = hash(readme);
  await access(join(adapter, 'node_modules/tar/package.json'));
  await access(join(adapter, 'node_modules/undici/package.json'));
  await cp(join(adapter, 'node_modules'), join(runtime, 'node_modules'), { recursive: true });
  const connector = join(output, 'connector');
  await writeConnector(connector, config, meta);
  return { config, baseline, runtime, connector, sourceHashes };
}

// Emit the connection files without staging or repacking the frozen runtime artifact.
export async function writeConnector(connector, config, meta) {
  config ??= JSON.parse(await readFile(join(adapter, 'package.json'), 'utf8'));
  meta ??= JSON.parse(await readFile(join(adapter, 'marketplace/connector-meta.json'), 'utf8'));
  if (!/^\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?$/.test(config.version)) throw Error('INVALID_VERSION');
  if (meta.name !== '文书脱敏工作台') throw Error('PRODUCT_NAME_MISMATCH');
  await mkdir(join(connector, 'skills/document-redaction'), { recursive: true });
  for (const name of ['icon.svg', 'skills/document-redaction/SKILL.md'])
    await copyFile(join(adapter, 'marketplace', name), join(connector, name));
  await writeFile(join(connector, 'connector-meta.json'), JSON.stringify({ ...meta, version: config.version }, null, 2) + '\n');
  const skill = await readFile(join(connector, 'skills/document-redaction/SKILL.md'), 'utf8');
  await writeFile(join(connector, 'skills/document-redaction/SKILL.md'), skill.replace('{{VERSION}}', config.version));
  const mcp = { mcpServers: { 'document-redactor': {
    type: 'stdio', command: 'npx', args: ['--yes', `${config.name}@${config.version}`],
    runtime: { type: 'node', version: config.engines.node },
    npmRegistries: ['https://registry.npmjs.org'], timeout: CONNECT_TIMEOUT_MS,
  } } };
  await writeFile(join(connector, 'mcp.json'), JSON.stringify(mcp, null, 2) + '\n');
  return { version: config.version, connector };
}

export async function build(output) {
  const staged = await stageRuntime(output);
  const packed = JSON.parse(execFileSync(process.platform === 'win32' ? 'npm.cmd' : 'npm',
    ['pack', '--ignore-scripts', '--json', '--pack-destination', output],
    { cwd: staged.runtime, encoding: 'utf8', windowsHide: true, shell: process.platform === 'win32' }))[0];
  const digest = hash(await readFile(join(output, packed.filename)));
  const record = { version: staged.config.version, engineVersion: staged.baseline.version,
    engineSourceCommit: staged.baseline.sourceCommit, engineFiles: Object.keys(staged.baseline.files).length,
    archive: packed.filename, bytes: packed.size, sha256: digest, gitRequired: false,
    npmPublished: false, marketplacePublished: false, sourceHashes: staged.sourceHashes,
    bundled: packed.bundled, files: packed.files.map(f => f.path) };
  await writeFile(join(output, 'BUILD.json'), JSON.stringify(record, null, 2) + '\n');
  await writeFile(join(output, 'SHA256SUMS.txt'), `${digest}  ${packed.filename}\n`);
  return { version: record.version, archive: join(output, packed.filename), sha256: digest, connector: staged.connector };
}
if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const connectorOnly = process.argv[2] === '--connector-only';
  if (connectorOnly && !process.argv[3]) throw Error('CONNECTOR_OUTPUT_REQUIRED');
  const output = resolve((connectorOnly ? process.argv[3] : process.argv[2]) || join(adapter, '.artifacts', JSON.parse(await readFile(join(adapter, 'package.json'), 'utf8')).version));
  await mkdir(dirname(output), { recursive: true });
  console.log(JSON.stringify(await (connectorOnly ? writeConnector(output) : build(output))));
}
