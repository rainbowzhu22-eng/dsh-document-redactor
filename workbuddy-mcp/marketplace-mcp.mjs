#!/usr/bin/env node
import { realpathSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { CONFIG } from './version.mjs';

export async function main() {
  const required = CONFIG.engines.node.match(/^>=(\d+)\.(\d+)\.(\d+)$/);
  if (!required) throw Error('INVALID_NODE_REQUIREMENT');
  const actual = process.versions.node.split('.').map(Number);
  const expected = required.slice(1).map(Number);
  const tooOld = actual.findIndex((n, i) => n !== expected[i]);
  if (!['darwin', 'win32'].includes(process.platform) || (tooOld >= 0 && actual[tooOld] < expected[tooOld]))
    throw Object.assign(Error('UNSUPPORTED_RUNTIME'), { code: 'UNSUPPORTED_RUNTIME' });
  process.env.DOCUMENT_REDACTOR_PROFILE = 'workbuddy';
  if (process.argv.includes('--prepare')) {
    const { WorkBuddyRuntime } = await import('./runtime-adapter.mjs');
    const { ROOT } = await import('./paths.mjs');
    const runtime = new WorkBuddyRuntime(ROOT);
    const abort = new AbortController();
    const cancel = () => abort.abort();
    process.once('SIGINT', cancel); process.once('SIGTERM', cancel);
    let previous;
    try {
      await runtime.prepare(abort.signal, stage => {
        const phase = runtime.setup?.phase || stage;
        if (phase !== previous) { process.stderr.write(JSON.stringify({ preparation: phase }) + '\n'); previous = phase; }
      });
      process.stdout.write(JSON.stringify({ prepared: true, version: CONFIG.version }) + '\n');
    } finally { process.off('SIGINT', cancel); process.off('SIGTERM', cancel); }
    return;
  }
  const { main: serve } = await import('./workbench-mcp.mjs');
  await serve();
}
if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) {
  main().catch(error => {
    const code = /^[A-Z_]+$/.test(error.code || '') ? error.code : 'START_FAILED';
    process.stderr.write(`文书脱敏工作台未能完成准备或启动（${code}），请检查网络后重试。\n`);
    process.exitCode = 1;
  });
}
