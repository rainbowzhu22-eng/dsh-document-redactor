"""041: binary/invalid text is rejected before an upload project is created."""
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest

from docx import Document

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'core/scripts'))
import contract_app_server as S
import contract_sensitive_detector as D
import contract_redactor as R


class TextImport(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='redactor-text-import-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.sessions = self.base / 'sessions'
        self.old_rules = os.environ.get('CONTRACT_DESENSITIZER_RULES_DIR')
        os.environ['CONTRACT_DESENSITIZER_RULES_DIR'] = str(self.base / 'rules')
        self.server = S.start_app_server('127.0.0.1', 0, str(self.sessions))
        self.rules_before = {str(p): p.read_bytes() for p in (self.base / 'rules').rglob('*') if p.is_file()}
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        doc = Document()
        doc.add_paragraph('审判员 周明远。金额1000元。')
        doc.add_table(rows=1, cols=1).cell(0, 0).text = '普通表格保留。'
        stream = io.BytesIO(); doc.save(stream); self.docx = stream.getvalue()

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=5)
        if self.old_rules is None:
            os.environ.pop('CONTRACT_DESENSITIZER_RULES_DIR', None)
        else:
            os.environ['CONTRACT_DESENSITIZER_RULES_DIR'] = self.old_rules

    def request(self, method, path, raw=None, headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=20)
        try:
            c.request(method, path, raw, headers or {})
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def upload(self, name, raw, mime='application/octet-stream', mode='redact'):
        boundary = 'synthetic-text-guard'
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="mode"\r\n\r\n{mode}\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="redaction_policy"\r\n\r\npreserve_transaction\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                f'Content-Type: {mime}\r\n\r\n').encode() + raw + f'\r\n--{boundary}--\r\n'.encode()
        status, data = self.request('POST', '/api/upload', body,
                                    {'Content-Type': 'multipart/form-data; boundary=' + boundary})
        return status, json.loads(data)

    def post(self, path, value):
        status, raw = self.request('POST', path, json.dumps(value).encode(),
                                   {'Content-Type': 'application/json'})
        self.assertEqual(status, 200, raw)
        return json.loads(raw)

    def project_files(self):
        return {str(p.relative_to(self.sessions)): hashlib.sha256(p.read_bytes()).hexdigest()
                for directory in self.sessions.iterdir()
                if directory.is_dir() and len(directory.name) == 12
                for p in directory.rglob('*') if p.is_file()}

    def test_binary_docx_rejected_in_both_text_extensions_and_modes(self):
        for name in ('renamed.txt', 'renamed.md'):
            for mode in ('redact', 'restore'):
                with self.subTest(name=name, mode=mode):
                    status, result = self.upload(name, self.docx, 'text/plain', mode)
                    self.assertEqual(status, 400)
                    self.assertEqual(result['code'], 'TEXT_FILE_BINARY')
                    self.assertNotIn('sid', result)
                    self.assertFalse(self.server.state.uploads)
                    self.assertFalse(self.project_files())
                    self.assertEqual({str(p): p.read_bytes() for p in (self.base / 'rules').rglob('*')
                                      if p.is_file()}, self.rules_before)

    def test_pdf_office_images_and_binary_control_bytes_rejected(self):
        for raw in (b'%PDF-1.7\nASCII PDF', b'PK\x05\x06',
                    b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1rest',
                    b'\x89PNG\r\n\x1a\nrest', b'plain\x00binary', b'plain\x01binary'):
            with self.subTest(raw=raw[:8]):
                status, result = self.upload('renamed.txt', raw)
                self.assertEqual(status, 400)
                self.assertEqual(result['code'], 'TEXT_FILE_BINARY')

    def test_invalid_encoding_does_not_get_replacement_characters(self):
        for raw in ('中文文本'.encode('gb18030'), '中文文本'.encode('utf-16'), b'bad\xfftext'):
            status, result = self.upload('encoded.txt', raw)
            self.assertEqual(status, 400)
            self.assertEqual(result['code'], 'TEXT_ENCODING_UNSUPPORTED')
            self.assertIn('UTF-8', result['error'])
        self.assertFalse(self.project_files())

    def test_detector_direct_entry_also_rejects_binary(self):
        source = self.base / 'renamed.txt'; source.write_bytes(self.docx)
        with self.assertRaises(D.TextImportError):
            D.load_document(str(source))
        self.assertEqual(source.read_bytes(), self.docx)

    def test_valid_docx_mime_does_not_override_actual_docx_parsing(self):
        for mime in ('text/plain', 'application/octet-stream',
                     'application/vnd.openxmlformats-officedocument.wordprocessingml.document'):
            status, result = self.upload('synthetic.docx', self.docx, mime)
            self.assertEqual(status, 200, result)
            payload = self.server.state.get(result['sid'])['review_payload']
            text = '\n'.join(block['text'] for block in payload['blocks'])
            self.assertIn('周明远', text); self.assertIn('普通表格保留', text)
            self.assertNotIn('docProps/core.xml', text); self.assertNotIn('\ufffd', text)

    def test_valid_utf8_txt_markdown_bom_and_line_endings(self):
        for name, text in [('plain.txt', '中文、emoji🙂\r\n\t普通正文。'),
                           ('notes.md', '# 标题\n\n**正文**与`PK`文字。'),
                           ('bom.txt', '\ufeff中文正文。')]:
            raw = text.encode('utf-8')
            status, result = self.upload(name, raw)
            self.assertEqual(status, 200, result)
            source = Path(self.server.state.get(result['sid'])['input_path'])
            self.assertEqual(source.read_bytes(), raw)

    def test_rejection_preserves_prior_export_and_next_upload_can_succeed(self):
        raw = '审判员 周明远\n普通正文。'.encode()
        status, first = self.upload('original.txt', raw); self.assertEqual(status, 200)
        sid = first['sid']; payload = self.server.state.get(sid)['review_payload']
        selection = {'enabled_types': [t['id'] for t in payload['types']], 'confirmed': True,
                     'items': [{'type': m['t'], 'offset': [m['s'], m['e']]}
                               for b in payload['blocks'] for m in b.get('marks', [])]}
        plan = self.post('/api/export-plan/' + sid, selection)
        selection['selection_digest'] = plan['selection_digest']
        exported = self.post('/api/apply/' + sid, selection)
        self.assertEqual((exported['applied'], exported['skipped']), (1, 0))
        before = self.project_files()
        self.assertEqual(self.upload('renamed.txt', self.docx)[0], 400)
        after = self.project_files()
        self.assertEqual(after, before)
        status, downloaded = self.request('GET', exported['output_url']); self.assertEqual(status, 200)
        self.assertNotIn('周明远', downloaded.decode())
        output = self.base / 'output.txt'; output.write_bytes(downloaded)
        restored = self.base / 'restored.txt'
        mapping = next((self.sessions / sid / 'out').glob('*.mapping.json'))
        R.restore_file(str(output), str(mapping), str(restored), write_log=False)
        self.assertEqual(restored.read_bytes(), raw)
        self.assertEqual(self.upload('next.md', '后续正常文本。'.encode())[0], 200)


if __name__ == '__main__':
    unittest.main()
