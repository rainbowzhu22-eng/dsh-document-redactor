import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { readFile } from 'node:fs/promises';
import { connectClients } from './install.mjs';
const action = process.argv[2] || 'open';
if (!['mcp', 'open', 'stop', 'status', 'connect', 'disconnect', 'rules-context', 'rules-submit'].includes(action) || process.argv.length > 3) throw Error('未知操作。');
const base = process.env.DOCUMENT_REDACTOR_HOME && dirname(process.env.DOCUMENT_REDACTOR_HOME);
if (!base) throw Error('请使用安装目录中的启动入口。');
if (action === 'connect' || action === 'disconnect') {
  console.log(await connectClients(base, ['auto'], { remove: action === 'disconnect' }));
  console.log(action === 'disconnect' ? '以上逐项结果为准；文书、映射与导出件保留。' : '请重开客户端会话。');
} else if (action === 'mcp') {
  const { main } = await import('../workbuddy-mcp/workbench-mcp.mjs');
  await main();
} else {
  const { connectWorkbench, control } = await import('../workbuddy-mcp/owner-client.mjs');
  if (action === 'rules-context') {
    console.log(JSON.stringify(await control('rules-context')));
  } else if (action === 'rules-submit') {
    let raw = '';
    for await (const chunk of process.stdin) {
      raw += chunk;
      if (Buffer.byteLength(raw) > 196608) throw Error('方案过大。');
    }
    const value = JSON.parse(raw);
    if (!value || Object.keys(value).sort().join(',') !== 'id,plan') throw Error('方案格式无效。');
    console.log(JSON.stringify(await control({ action: 'rules-submit', id: value.id, plan: value.plan })));
  } else if (action === 'stop') {
    try {
      await control('stop');
      const state = JSON.parse(await readFile(join(process.env.DOCUMENT_REDACTOR_HOME, 'workbench-state.json'), 'utf8'));
      if (!Number.isSafeInteger(state.pid) || state.pid < 2) throw Error('INVALID_PID');
      process.kill(state.pid, 'SIGTERM');
      let stopped = false;
      for (let i = 0; i < 30; i++) {
        try { process.kill(state.pid, 0); }
        catch (error) { if (error.code === 'ESRCH') { stopped = true; break; } throw error; }
        await new Promise(resolve => setTimeout(resolve, 100));
      }
      console.log(stopped ? '工作台已停止，项目仍保存在本机。' : '已发出停止请求，请稍后检查。');
    }
    catch { console.log('没有可连接的文书服务。'); }
  } else {
    const workbench = await connectWorkbench();
    if (action === 'open') await workbench.open();
    console.log(action === 'open' ? '工作台已在本机浏览器打开。' : workbench.service.snapshot());
  }
}
