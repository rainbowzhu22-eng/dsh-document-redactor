import { build } from 'esbuild';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { join } from 'node:path';
import { PACKAGE, ADAPTER } from './paths.mjs';

// The desktop UI is compiled from the exact released plugin source.
const buildPackage = process.env.REDACTOR_BUILD_PACKAGE || PACKAGE;
const output = process.env.REDACTOR_BUILD_OUTPUT || join(ADAPTER, 'web');
const label = process.env.REDACTOR_BUILD_LABEL || 'WorkBuddy';
const source = await readFile(join(buildPackage, 'client.js'), 'utf8');
await mkdir(output, { recursive: true });
await build({
  entryPoints: [join(ADAPTER, 'browser.jsx')],
  outfile: join(output, 'workbench.js'), bundle: true, minify: false,
  format: 'iife', define: { 'process.env.NODE_ENV': '"production"' },
  plugins: [{
    name: 'released-redactor-ui',
    setup(builder) {
      builder.onResolve({ filter: /client-entry\.js$/ }, () => ({
        path: 'released-client', namespace: 'released-client',
      }));
      builder.onLoad({ filter: /.*/, namespace: 'released-client' }, () => ({
        loader: 'js', resolveDir: ADAPTER,
        contents: `import React from 'react';
let client;
const registerModule = { load(spec) { client = spec.factory(name => {
  if (name === 'react') return React;
  throw Error('Unknown dependency');
}); } };
${source.replace('window.__ModuleLoader__.load', 'registerModule.load').replaceAll('DSH', label)}
export default client;`,
      }));
    },
  }],
});
if (process.env.REDACTOR_BUILD_SCRIPT_ONLY !== '1') await writeFile(join(output, 'index.html'), `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>文书脱敏工作台 · ${label}</title>
<style>html,body,#root{height:100%;margin:0}#return-notice{position:fixed;inset:auto 20px 20px;z-index:999;background:#fff;padding:16px;border:1px solid #aaa}</style>
</head><body><div id="root"></div><p id="return-notice" hidden>可以返回 ${label} 会话。已保存项目可从历史记录继续查看。 <button onclick="this.parentElement.hidden=true">关闭提示</button></p>
<script src="/assets/workbench.js"></script><script src="/assets/native-rules.js"></script></body></html>`);
