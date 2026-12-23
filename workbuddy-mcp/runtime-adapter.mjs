import { spawn } from 'node:child_process';
import { openSync, closeSync } from 'node:fs';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import { LocalRuntime } from './engine.mjs';
import { ADAPTER, PACKAGE } from './paths.mjs';
import { ensurePython, pythonEnvironment } from './python-bootstrap.mjs';

export class WorkBuddyRuntime extends LocalRuntime {
  async prepare(signal, onProgress = () => {}, options = {}) {
    this.setup = { phase: 'checking' };
    try {
      const python = await ensurePython(this.root, { signal, onProgress: value => {
        this.setup = value;
        onProgress('environment');
      } });
      Object.assign(process.env, pythonEnvironment());
      delete process.env.PYTHONHOME;
      delete process.env.PYTHONPATH;
      process.env.DSH_REDACTOR_PYTHON = python;
      this.setup = { phase: 'dependencies' };
      const result = await super.prepare(signal, onProgress, options);
      this.setup = { phase: 'ready' };
      return result;
    } catch (error) {
      this.setup = { phase: 'error', code: [
        'UNSUPPORTED_PLATFORM', 'PYTHON_DOWNLOAD_FAILED', 'PYTHON_SIZE_MISMATCH',
        'PYTHON_CHECKSUM_MISMATCH', 'UNSAFE_PYTHON_ARCHIVE', 'PYTHON_ARCHIVE_TOO_LARGE',
        'PYTHON_VALIDATION_FAILED', 'PYTHON_INSTALL_BUSY', 'UNSAFE_RUNTIME_DIRECTORY',
        'UNSAFE_RUNTIME_LOCK', 'RUNTIME_CACHE_CONFLICT',
      ].includes(error.code) ? error.code : 'ENVIRONMENT_FAILED' };
      throw error;
    }
  }

  launch(python, signal) {
    // Inherit the file directly: no discarded errors and no host-drained pipe
    // that can stall Python HTTP responses when the desktop event loop is busy.
    const logFd = openSync(join(this.root, 'service.log'), 'a', 0o600);
    let child;
    try {
      child = spawn(python, ['-B', join(ADAPTER, 'serve_workbench.py'), this.root, PACKAGE], {
        stdio: ['pipe', 'pipe', logFd], detached: process.platform !== 'win32', windowsHide: true,
        env: { ...process.env, PYTHONUNBUFFERED: '1', PYTHONDONTWRITEBYTECODE: '1' },
      });
    } finally { closeSync(logFd); }
    let forceTimer;
    const cancel = () => {
      if (child.exitCode !== null || child.signalCode !== null || !child.pid) return;
      child.stdin.end();
      forceTimer ??= setTimeout(() => {
        if (process.platform === 'win32') {
          const killer = spawn('taskkill', ['/PID', String(child.pid), '/T', '/F'],
            { shell: false, windowsHide: true, stdio: 'ignore' });
          killer.on('error', () => {});
        } else { try { process.kill(-child.pid, 'SIGTERM'); } catch {} }
      }, 4000);
    };
    signal.addEventListener('abort', cancel, { once: true });
    if (signal.aborted) cancel();
    const closed = new Promise(resolve => {
      child.once('close', () => {
        clearTimeout(forceTimer);
        signal.removeEventListener('abort', cancel);
        resolve();
      });
      child.once('error', () => resolve());
    });
    const ready = new Promise((resolve, reject) => {
      const timer = setTimeout(() => { cancel(); reject(Error('START_TIMEOUT')); }, 45000);
      const lines = createInterface({ input: child.stdout });
      lines.on('line', line => {
        if (line.length > 512) return;
        try {
          const event = JSON.parse(line);
          if (event.type === 'ready') { clearTimeout(timer); resolve(event); }
        } catch {}
      });
      child.once('error', error => { clearTimeout(timer); reject(error); });
      child.once('close', () => {
        clearTimeout(timer); lines.close(); reject(Error('SERVICE_STOPPED'));
      });
    });
    return { ready, closed, stop: async () => { cancel(); await closed; } };
  }
}
