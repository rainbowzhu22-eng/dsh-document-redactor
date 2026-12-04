"""Eight scoped installer/MCP checks; no business dependencies or model calls."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time

parser = argparse.ArgumentParser()
parser.add_argument('archive')
parser.add_argument('--report', required=True)
args = parser.parse_args()
results = {'platform': sys.platform, 'checks': [], 'model_calls': 0, 'desktop_test': False}
def passed(name):
    results['checks'].append(name)
    print('PASS ' + name, flush=True)

with tempfile.TemporaryDirectory(prefix='redactor-friend-') as temporary:
    base = Path(temporary)
    with tarfile.open(args.archive) as tar:
        for member in tar.getmembers():
            assert not member.name.startswith('/') and '..' not in Path(member.name).parts
            assert member.isfile() or member.isdir()
            tar.extract(member, base)
    root = next(p for p in base.iterdir() if p.is_dir())
    manifest = json.loads((root / 'MANIFEST.json').read_text(encoding='utf-8'))
    assert manifest['engine_version'] == '1.5.0-dev.7' and manifest['engine_files'] == 48
    for name, expected in manifest['files'].items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == expected
    passed('manifest_and_released_engine')
    target, data, config = base / 'installed', base / 'private-data', base / 'mcp.json'
    original = {'mcpServers': {'existing-test': {'command': 'preserve-existing'}}, 'otherSetting': 17}
    config.write_text(json.dumps(original), encoding='utf-8')
    def install(path=config, package=root):
        return subprocess.run(['node', str(package / 'install.mjs'), '--register', '--destination', str(target),
                               '--data-home', str(data), '--config', str(path)],
                              capture_output=True, text=True, encoding='utf-8', timeout=30)
    first = install()
    assert first.returncode == 0, first.stderr[-1200:]
    merged = json.loads(config.read_text(encoding='utf-8'))
    assert merged['mcpServers']['existing-test'] == original['mcpServers']['existing-test']
    assert merged['otherSetting'] == 17
    assert list(data.glob('mcp-backup-*.json'))
    passed('install_register_preserves_existing_settings')
    before = config.read_bytes()
    assert install().returncode == 0 and config.read_bytes() == before
    assert len(list(data.glob('mcp-backup-*.json'))) == 1
    passed('repeat_install_is_idempotent')
    malformed = base / 'invalid.json'
    malformed.write_text('{invalid', encoding='utf-8')
    assert install(malformed).returncode != 0 and malformed.read_text(encoding='utf-8') == '{invalid'
    passed('malformed_config_is_preserved')
    conflict = base / 'conflict.json'
    conflict.write_text(json.dumps({'mcpServers': {'document-redactor': {'command': 'do-not-replace'}}}), encoding='utf-8')
    before = conflict.read_bytes()
    assert install(conflict).returncode != 0 and conflict.read_bytes() == before
    passed('same_name_conflict_is_preserved')
    service = merged['mcpServers']['document-redactor']
    environment = {**os.environ, **service['env'], 'CODEBUDDY_HOST': 'workbuddy-desktop'}
    process = subprocess.Popen(['node', *service['args']], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, encoding='utf-8', env=environment)
    lines = queue.Queue()
    def collect():
        for line in process.stdout:
            lines.put(line)
        lines.put(None)
    threading.Thread(target=collect, daemon=True).start()
    def request(identifier, method, params):
        process.stdin.write(json.dumps({'jsonrpc': '2.0', 'id': identifier, 'method': method, 'params': params}) + '\n')
        process.stdin.flush()
        line = lines.get(timeout=25)
        assert line, 'MCP process exited'
        return json.loads(line)
    sample = root / '合成样本/sample.docx'
    sample_before = sample.read_bytes()
    try:
        assert 'result' in request(1, 'initialize', {'protocolVersion': '2025-11-25', 'capabilities': {}})
        process.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        process.stdin.flush()
        assert len(request(2, 'tools/list', {})['result']['tools']) == 5
        opened = request(3, 'tools/call', {'name': 'redaction_open', 'arguments': {}})['result']
        assert opened['_meta']['workbuddy']['ui']['launchSurface'] == 'panel'
        resource = request(4, 'resources/read', {'uri': opened['_meta']['ui']['resourceUri']})['result']
        assert resource['contents'][0]['mimeType'] == 'text/html;profile=mcp-app'
        passed('installed_stdio_tools_native_panel_and_resource')
        denied = request(5, 'tools/call', {'name': 'redaction_open', 'arguments': {'path': str(sample)}})
        assert denied.get('error', {}).get('code') == -32602
        assert sample.read_bytes() == sample_before
        passed('arbitrary_path_arguments_denied_original_unchanged')
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=5)
        state = data / 'workbench-state.json'
        if state.exists():
            pid = json.loads(state.read_text(encoding='utf-8'))['pid']
            if os.name == 'nt':
                # PID comes only from this freshly created private test directory.
                subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True, timeout=10)
                listing = subprocess.run(['tasklist', '/FI', 'PID eq ' + str(pid), '/FO', 'CSV', '/NH'],
                                         capture_output=True, text=True, timeout=10).stdout
                assert ('"' + str(pid) + '"') not in listing
            else:
                actual = subprocess.run(['/bin/ps', '-p', str(pid), '-o', 'command='], capture_output=True, text=True).stdout
                assert str(target / 'workbuddy-mcp/run_local.mjs') in actual
                os.kill(pid, signal.SIGTERM)
                for _ in range(40):
                    if not subprocess.run(['/bin/ps', '-p', str(pid), '-o', 'pid='], capture_output=True, text=True).stdout.strip():
                        break
                    time.sleep(0.1)
                else:
                    raise AssertionError('Owned daemon did not stop')
    tampered = base / 'tampered'
    shutil.copytree(root, tampered)
    with (tampered / 'app/workbuddy-mcp/paths.mjs').open('a') as file:
        file.write('\n// changed after packaging\n')
    previous = config.read_bytes()
    assert install(package=tampered).returncode != 0 and config.read_bytes() == previous
    passed('tampered_payload_rejected_without_config_change')
assert len(results['checks']) == 8
results['passed'] = True
results['owned_processes_stopped'] = True
Path(args.report).write_text(json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
