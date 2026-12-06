"""Restore a renamed local export through production HTTP handlers, without JSON selection."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from xml.etree import ElementTree as ET

from docx import Document

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'core/scripts'))
import contract_app_server as app


class LocalRestore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='redactor-local-restore-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / 'sessions'
        self.previous_rules = os.environ.get('CONTRACT_DESENSITIZER_RULES_DIR')
        os.environ['CONTRACT_DESENSITIZER_RULES_DIR'] = str(self.root / 'rules')
        self.addCleanup(self.restore_environment)
        doc = Document()
        doc.add_paragraph('联系人：张合成；邮箱：demo.person@example.invalid；金额：12345.67元。')
        doc.add_table(rows=1, cols=1).cell(0, 0).text = 'Keep delivery clause.'
        doc.sections[0].header.paragraphs[0].text = '合成页眉 demo.person@example.invalid'
        doc.sections[0].footer.paragraphs[0].text = '合成页脚 demo.person@example.invalid'
        self.source = self.root / 'original.docx'
        self.expected_applied = 3
        doc.save(self.source)
        self.start()
        self.addCleanup(self.stop)

    def restore_environment(self):
        if self.previous_rules is None:
            os.environ.pop('CONTRACT_DESENSITIZER_RULES_DIR', None)
        else:
            os.environ['CONTRACT_DESENSITIZER_RULES_DIR'] = self.previous_rules

    def start(self):
        self.server = app.start_app_server('127.0.0.1', 0, str(self.work))
        self.origin = 'http://127.0.0.1:' + str(self.server.server_port)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def request(self, path, body=None, kind=None):
        headers = {'Origin': self.origin}
        if kind:
            headers['Content-Type'] = kind
        request = urllib.request.Request(self.origin + path, body, headers)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as response:
            return response.code, response.read()

    def post(self, path, value):
        status, raw = self.request(path, json.dumps(value).encode(), 'application/json')
        return status, json.loads(raw)

    def upload(self, data, name, mode='redact'):
        boundary = 'local-restore-original-input'
        fields = ''.join('--' + boundary + '\r\nContent-Disposition: form-data; name="' + k +
                         '"\r\n\r\n' + v + '\r\n' for k, v in
                         [('mode', mode), ('redaction_policy', 'preserve_transaction')])
        body = (fields + '--' + boundary + '\r\nContent-Disposition: form-data; name="file"; filename="' + name +
                '"\r\nContent-Type: application/octet-stream\r\n\r\n').encode() + data + ('\r\n--' + boundary + '--\r\n').encode()
        status, raw = self.request('/api/upload', body, 'multipart/form-data; boundary=' + boundary)
        self.assertEqual(status, 200, raw)
        result = json.loads(raw)
        self.assertTrue(result['ok'], result)
        return result

    def export(self):
        upload = self.upload(self.source.read_bytes(), self.source.name)
        sid = upload['sid']
        selection = {'enabled_types': ['EMAIL'], 'confirmed': True}
        status, plan = self.post('/api/export-plan/' + sid, selection)
        self.assertEqual(status, 200, plan)
        status, result = self.post('/api/apply/' + sid, {**selection, 'selection_digest': plan['selection_digest']})
        self.assertEqual(status, 200, result)
        self.assertEqual(result['applied'], self.expected_applied)
        path = self.work / sid / 'out' / result['output_name']
        return path, Path(str(path) + '.mapping.json')

    def test_renamed_word_reupload_restores_after_restart_without_external_mapping(self):
        exported, _ = self.export()
        original_bytes = self.source.read_bytes()
        self.stop()
        self.start()
        upload = self.upload(exported.read_bytes(), 'renamed (6).docx', 'restore')
        self.assertEqual(upload['mapping_source'], 'local_history')
        status, page = self.request(upload['redirect'])
        self.assertEqual(status, 200)
        self.assertIn('无需寻找或上传JSON'.encode(), page)
        status, result = self.post('/api/restore/' + upload['sid'], {'mapping': None})
        self.assertEqual((status, result['applied'], result['skipped']), (200, 3, 0))
        _, restored = self.request(result['output_url'])
        target = self.root / 'restored.docx'
        target.write_bytes(restored)
        with zipfile.ZipFile(self.source) as a, zipfile.ZipFile(target) as b:
            for name in ['word/document.xml', 'word/header1.xml', 'word/footer1.xml']:
                text = lambda z: ''.join(t.text or '' for t in ET.fromstring(z.read(name)).iter(
                    '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'))
                self.assertEqual(text(a), text(b), name)
        self.assertEqual(self.source.read_bytes(), original_bytes)
        self.assertFalse(any('customXml/' in n for n in zipfile.ZipFile(exported).namelist()))

    def test_modified_document_is_not_matched_by_filename_or_placeholders(self):
        exported, _ = self.export()
        changed = self.root / exported.name
        changed.write_bytes(exported.read_bytes() + b'edited-copy')
        self.assertEqual(app._find_local_restore_mapping(str(self.work), str(changed)), (None, False))

    def roundtrip_text(self, extension):
        self.source = self.root / ('original' + extension)
        self.source.write_text('联系：demo.person@example.invalid\nKeep delivery clause.\n', encoding='utf-8')
        self.expected_applied = 1
        exported, _ = self.export()
        upload = self.upload(exported.read_bytes(), 'renamed' + extension, 'restore')
        self.assertEqual(upload['mapping_source'], 'local_history')
        status, result = self.post('/api/restore/' + upload['sid'], {'mapping': None})
        self.assertEqual((status, result['applied']), (200, 1))
        _, restored = self.request(result['output_url'])
        # The existing plain-text writer normalizes a final line ending. Check
        # restored text and internal line breaks, not a new byte-preservation claim.
        self.assertEqual(restored.decode('utf-8').rstrip('\r\n'),
                         self.source.read_text(encoding='utf-8').rstrip('\r\n'))

    def test_txt_reupload_automatically_restores_from_its_local_project(self):
        self.roundtrip_text('.txt')

    def test_markdown_reupload_automatically_restores_from_its_local_project(self):
        self.roundtrip_text('.md')

    def test_edited_word_can_select_its_local_project_without_a_json_file(self):
        exported, _ = self.export()
        edited = self.root / 'edited.docx'
        doc = Document(exported)
        doc.add_paragraph('已补充的复核意见')
        doc.save(edited)
        upload = self.upload(edited.read_bytes(), 'edited.docx', 'restore')
        self.assertFalse(upload['mapping_found'])
        _, page = self.request(upload['redirect'])
        self.assertIn('请选择对应项目'.encode(), page)
        choice = {'project_sid': exported.parent.parent.name, 'output_name': exported.name}
        status, result = self.post('/api/restore/' + upload['sid'], choice)
        self.assertEqual((status, result['applied']), (200, 3))
        _, raw = self.request(result['output_url'])
        target = self.root / 'edited-restored.docx'
        target.write_bytes(raw)
        document = Document(target)
        self.assertIn('已补充的复核意见', '\n'.join(p.text for p in document.paragraphs))
        self.assertIn('demo.person@example.invalid', document.paragraphs[0].text)

    def test_project_selection_rejects_paths_outside_the_history_project(self):
        exported, _ = self.export()
        upload = self.upload(exported.read_bytes(), 'copy.docx', 'restore')
        status, result = self.post('/api/restore/' + upload['sid'], {
            'project_sid': exported.parent.parent.name, 'output_name': '../original.docx'})
        self.assertEqual(status, 400)
        self.assertFalse(result['ok'])

    def test_distinct_maps_for_identical_output_require_explicit_selection(self):
        exported, mapping = self.export()
        other = self.work / 'aaaaaaaaaaaa' / 'out'
        other.mkdir(parents=True)
        shutil.copyfile(exported, other / exported.name)
        data = json.loads(mapping.read_text())
        data['source']['sha256'] = '0' * 64
        (other / mapping.name).write_text(json.dumps(data))
        upload = self.upload(exported.read_bytes(), 'renamed.docx', 'restore')
        self.assertFalse(upload['mapping_found'])
        status, result = self.post('/api/restore/' + upload['sid'], {'mapping': None})
        self.assertEqual((status, result['code']), (409, 'RESTORE_LOCAL_MAPPING_AMBIGUOUS'))

    def test_repeated_identical_exports_are_not_made_ambiguous_by_timestamps(self):
        exported, mapping = self.export()
        other = self.work / 'bbbbbbbbbbbb' / 'out'
        other.mkdir(parents=True)
        shutil.copyfile(exported, other / exported.name)
        data = json.loads(mapping.read_text())
        data['generated_at'] = '2000-01-01T00:00:00Z'
        data['source']['name'] = 'renamed-original.docx'
        (other / mapping.name).write_text(json.dumps(data))
        matched, ambiguous = app._find_local_restore_mapping(str(self.work), str(exported))
        self.assertTrue(matched)
        self.assertFalse(ambiguous)

    def test_deleted_or_linked_maps_do_not_escape_the_local_project(self):
        exported, mapping = self.export()
        outside = self.root / 'outside.mapping.json'
        mapping.rename(outside)
        self.assertEqual(app._find_local_restore_mapping(str(self.work), str(exported)), (None, False))
        if os.name != 'nt':
            mapping.symlink_to(outside)
            self.assertEqual(app._find_local_restore_mapping(str(self.work), str(exported)), (None, False))


if __name__ == '__main__':
    unittest.main()
