"""Synthetic Excel through the installed production HTTP and native-save paths."""
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from urllib.parse import quote
import urllib.request
import zipfile
from xml.etree import ElementTree as ET

# Node writes UTF-8 JSON to the pipe; Windows text stdin may use a legacy code
# page, including under -I. Decode bytes explicitly so CJK install paths survive.
settings = json.loads(sys.stdin.buffer.read().decode('utf-8'))
origin, cookie = settings['origin'], settings['cookie']
output = Path(settings['output']); output.mkdir(parents=True, exist_ok=True)
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def request(path, body=None, kind=None):
    headers = {'Cookie': cookie, 'Origin': origin, 'X-Local-Project': '1'}
    if kind:
        headers['Content-Type'] = kind
    req = urllib.request.Request(origin + path, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as response:
        return response.read()


def post(path, value):
    return json.loads(request(path, json.dumps(value).encode(), 'application/json'))


def verify_persisted(cases):
    for case in cases:
        detail = request('/history/detail/' + case['sid']).decode()
        assert '未保存当时的选项' not in detail
        assert '保留金额、日期' in detail
        downloaded = request('/history/download/' + case['sid'] + '/' + quote(case['outputName']))
        assert sha(downloaded) == case['exportSha256']
    return True


if settings.get('verifyRestart'):
    assert verify_persisted(settings['cases'])
    print(json.dumps({'pass': True, 'restartHistoryAndDownload': True}))
    sys.exit(0)

health = json.loads(request('/health'))
assert health['version'] == settings['version']
root = Path(settings['dataRoot'])
assert json.loads((root / 'sessions/service-state.json').read_text(encoding='utf-8'))['version'] == settings['version']
replacements = {'虚构甲': '[姓名甲]', '虚构乙': '[姓名乙]', '13800138000': '[电话甲]',
                '13900139000': '[电话乙]', '虚构隐藏标记': '[隐藏内容]', '虚构批注人': '[批注作者]'}
cases = []
for filename, formula_count in [('register.xlsx', 0), ('formula.xlsx', 4)]:
    source = Path(settings['fixtures']) / filename
    original = source.read_bytes()
    boundary = 'installed-excel-acceptance'
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="mode"\r\n\r\nredact\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="redaction_policy"\r\n\r\npreserve_transaction\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            'Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n\r\n').encode()
    body += original + f'\r\n--{boundary}--\r\n'.encode()
    uploaded = json.loads(request('/api/upload', body, 'multipart/form-data; boundary=' + boundary))
    assert uploaded['ok'], uploaded
    sid = uploaded['sid']
    page = request(uploaded['redirect'])
    payload = json.loads(re.search(rb'id="payload">(.*?)</script>', page, re.S)[1])
    assert payload['formula_count'] == formula_count
    edits = {}
    for field in payload['fields']:
        if field.get('readonly'):
            continue
        text = field['text']
        for old, new in replacements.items():
            text = text.replace(old, new)
        if text != field['text']:
            edits[str(field['id'])] = text
    result = post('/api/xlsx/export/' + sid, {'edits': edits, 'acknowledged': True})
    assert result['ok'], result
    raw = request(result['url'])
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert archive.testzip() is None
        roots = [ET.fromstring(archive.read(name)) for name in archive.namelist()
                 if name.endswith(('.xml', '.rels', '.vml'))]
        text = '\n'.join(''.join(tree.itertext()) for tree in roots)
        secrets = [*replacements, '虚构文档属性作者'] if not formula_count else ['13800138000']
        assert all(secret not in text for secret in secrets)
        ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
        formulas = [cell for tree in roots for cell in tree.iter(ns + 'c') if cell.find(ns + 'f') is not None]
        assert len(formulas) == formula_count
        assert all(cell.find(ns + 'v') is None for cell in formulas)
    history = json.loads((root / 'sessions' / sid / 'private/review-history.json').read_text(encoding='utf-8'))
    assert len(history['exports']) == 1
    entry = history['exports'][0]
    assert entry['output_sha256'] == sha(raw)
    assert entry['options']['policy'] == 'preserve_transaction'
    assert len([x for x in entry['choices'] if x['type'] == 'XLSX_FORMULA']) == formula_count
    (output / filename).write_bytes(raw)
    # Exercise both default and chosen-folder saves using the production manager.
    post('/native-export', {'action': 'reset-directory'})
    saved = post('/native-export', {'action': 'save', 'sid': sid, 'name': entry['output_name']})
    assert Path(saved['path']).read_bytes() == raw
    chosen = output / '自选保存目录'; chosen.mkdir(exist_ok=True)
    post('/native-export', {'action': 'set-directory', 'directory': str(chosen.resolve())})
    selected = post('/native-export', {'action': 'save', 'sid': sid, 'name': entry['output_name']})
    duplicate = post('/native-export', {'action': 'save', 'sid': sid, 'name': entry['output_name']})
    assert selected['path'] != duplicate['path']
    assert Path(selected['path']).read_bytes() == Path(duplicate['path']).read_bytes() == raw
    assert source.read_bytes() == original
    cases.append({'filename': filename, 'sid': sid, 'outputName': entry['output_name'],
                  'sourceSha256': sha(original), 'exportSha256': sha(raw),
                  'formulasPreserved': formula_count, 'oldFormulaCachesCleared': True,
                  'targetValuesAbsent': True, 'defaultAndSelectedSaveMatchExport': True,
                  'collisionPreservesExistingFile': True, 'historySnapshotMatchesExport': True,
                  'originalUnchanged': True})
assert verify_persisted(cases)
events_text = (root / 'sessions/service-events.jsonl').read_text(encoding='utf-8')
events = [json.loads(line) for line in events_text.splitlines()]
for case in cases:
    rows = [x for x in events if x.get('sid') == case['sid'] and x.get('operation') == 'xlsx-export']
    assert [x['phase'] for x in rows] == ['export-started', 'workbook-generated', 'history-prepared',
                                       'output-written', 'history-saved', 'response-sent']
    assert rows[-1]['status'] == 200
assert not any(value in events_text for value in ['13800138000', '虚构甲', 'formula.xlsx'])
assert 'method=POST status=200' in (root / 'service.log').read_text(encoding='utf-8')
print(json.dumps({'pass': True, 'cases': cases, 'versionMatchesPackage': True,
                  'serviceLogWritten': True, 'exportStagesWrittenWithoutDocumentValues': True}))
