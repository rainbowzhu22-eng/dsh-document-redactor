import { mkdir, readFile, writeFile, access } from 'node:fs/promises';
import { join, dirname } from 'node:path';

export function sanitizeDiagnostics(text, home) {
  return String(text).split(home).join('<task-home>').split(dirname(home)).join('<task-temp>')
    .replace(/https?:\/\/\S+/g, '<download-source>')
    .replace(/[\"']?(?:authorization|(?:access|refresh|owner|api)[_-]?token|password|secret)[\"']?\s*[:=]\s*[^\r\n]*/gi, '<credential-redacted>');
}
export async function captureDiagnostics(output, home, stderr, error) {
  await mkdir(output, { recursive: true });
  const result = { error: error?.name, message: sanitizeDiagnostics(error?.message || '', home),
    npmStderr: sanitizeDiagnostics(stderr, home) };
  for (const [key, name, limit] of [
    ['environmentTail', 'workbench-data/environment.log', 100],
    ['protocolEvents', 'workbench-data/protocol-events.jsonl', 20],
  ]) {
    try { result[key] = sanitizeDiagnostics((await readFile(join(home, name), 'utf8')).split('\n').slice(-limit).join('\n'), home); }
    catch (e) { result[key] = e.code === 'ENOENT' ? 'not-created' : 'unreadable'; }
  }
  // Owner state contains a private token; preserve only whether the owner was launched.
  try { await access(join(home, 'workbench-state.json')); result.ownerStatePresent = true; }
  catch { result.ownerStatePresent = false; }
  await writeFile(join(output, 'diagnostics.json'), JSON.stringify(result, null, 2) + '\n');
}
