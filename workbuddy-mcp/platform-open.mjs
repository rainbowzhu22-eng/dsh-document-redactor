import { spawn } from 'node:child_process';

export function openCommand(target, platform = process.platform) {
  if (platform === 'darwin') return ['/usr/bin/open', [target]];
  if (platform === 'win32') return ['rundll32.exe', ['url.dll,FileProtocolHandler', target]];
  return ['xdg-open', [target]];
}

export async function openLocal(target) {
  const [command, args] = openCommand(target);
  await new Promise((resolve, reject) => {
    const child = spawn(command, args, { shell: false, windowsHide: true, stdio: 'ignore' });
    child.once('error', reject);
    child.once('close', code => code === 0 ? resolve() : reject(Error('OPEN_FAILED')));
  });
}
