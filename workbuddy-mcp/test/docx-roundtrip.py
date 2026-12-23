"""One synthetic DOCX through the unchanged HTTP review/export/save endpoints."""
import hashlib
import json
from pathlib import Path
import sys
import urllib.request
import zipfile
from xml.etree import ElementTree as ET

settings = json.loads(sys.stdin.buffer.read().decode('utf-8'))
origin, cookie = settings['origin'], settings['cookie']
source = Path(settings['source'])
output = Path(settings['output'])
original = source.read_bytes()
sha = hashlib.sha256(original).hexdigest()
assert sha == 'd12138cb6a98c801e9d4ff9b37426fbdd3d2449c2e16f940a2da212ed07955e8'
emails = (b'pilot.billing@example.invalid', b'pilot.service@example.invalid')

def request(path, body=None, content_type=None):
    headers = {'Cookie': cookie, 'Origin': origin}
    if content_type:
        headers['Content-Type'] = content_type
    req = urllib.request.Request(origin + path, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=90) as response:
        return response.read()

def post(path, data):
    return json.loads(request(path, json.dumps(data).encode(), 'application/json'))

boundary = 'workbuddy-synthetic-docx-boundary'
body = (('--' + boundary + '\r\nContent-Disposition: form-data; name="redaction_policy"\r\n\r\npreserve_transaction\r\n'
         '--' + boundary + '\r\nContent-Disposition: form-data; name="file"; filename="sample.docx"\r\n'
         'Content-Type: application/vnd.openxmlformats-officedocument.wordprocessingml.document\r\n\r\n').encode()
        + original + ('\r\n--' + boundary + '--\r\n').encode())
uploaded = json.loads(request('/api/upload', body, 'multipart/form-data; boundary=' + boundary))
assert uploaded.get('ok'), uploaded
sid = uploaded['sid']
review = request('/review?sid=' + sid)
assert all(email in review for email in emails), 'synthetic review did not contain both expected candidates'
selection = {'enabled_types': ['EMAIL'], 'confirmed': True}
plan = post('/api/export-plan/' + sid, selection)
assert plan.get('ok') and plan.get('selection_digest'), plan
result = post('/api/apply/' + sid, {**selection, 'selection_digest': plan['selection_digest']})
assert result.get('ok') and int(result['applied']) == 2 and int(result['skipped']) == 0, result
exported = request(result['output_url'])
output.mkdir(exist_ok=True, parents=True)
(output / 'export.docx').write_bytes(exported)
(output / 'source.docx').write_bytes(original)
with zipfile.ZipFile(output / 'export.docx') as z:
    assert not any(email in z.read(name) for name in z.namelist() for email in emails), 'original email remains in export'
    doc = ET.fromstring(z.read('word/document.xml'))
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    assert len(doc.findall('.//w:tbl', ns)) == 1
    assert 'Retain sample delivery clause.' in ''.join(doc.itertext())
    assert 'Synthetic document' in ''.join(doc.itertext())
saved = post('/native-export', {'action': 'save', 'sid': sid, 'name': result['output_name']})
assert Path(saved['path']).read_bytes() == exported
# The user's real next step: upload the downloaded file under a different name,
# without choosing a mapping JSON, then restore through the installed API.
restore_boundary = 'workbuddy-local-project-restore'
restore_body = (('--' + restore_boundary + '\r\nContent-Disposition: form-data; name="mode"\r\n\r\nrestore\r\n'
                 '--' + restore_boundary + '\r\nContent-Disposition: form-data; name="file"; filename="renamed-download.docx"\r\n'
                 'Content-Type: application/vnd.openxmlformats-officedocument.wordprocessingml.document\r\n\r\n').encode()
                + exported + ('\r\n--' + restore_boundary + '--\r\n').encode())
reuploaded = json.loads(request('/api/upload', restore_body, 'multipart/form-data; boundary=' + restore_boundary))
assert reuploaded.get('mapping_source') == 'local_history', reuploaded
restored_result = post('/api/restore/' + reuploaded['sid'], {'mapping': None})
assert restored_result.get('ok') and restored_result['applied'] == 2 and restored_result['skipped'] == 0, restored_result
restored = request(restored_result['output_url'])
(output / 'restored.docx').write_bytes(restored)
with zipfile.ZipFile(source) as a, zipfile.ZipFile(output / 'restored.docx') as b:
    for member in a.namelist():
        if member == 'word/document.xml' or member.startswith(('word/header', 'word/footer')) and member.endswith('.xml'):
            text = lambda z: ''.join(t.text or '' for t in ET.fromstring(z.read(member)).iter(
                '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'))
            assert text(a) == text(b), member
assert hashlib.sha256(source.read_bytes()).hexdigest() == sha
print(json.dumps({'pass': True, 'applied': 2, 'skipped': 0, 'originalUnchanged': True,
                  'headingAndTableRetained': True, 'nativeSaveMatchesExport': True,
                  'renamedReuploadRestoresWithoutJson': True, 'restored': 2,
                  'sourceSha256': sha, 'exportSha256': hashlib.sha256(exported).hexdigest(), 'sid': sid}))
