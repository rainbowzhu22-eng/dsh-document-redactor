"""033/034: real local HTTP exports and immutable local choice history."""
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from docx import Document
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'core/scripts'))
import contract_app_server as S
import contract_sensitive_detector as D
import contract_review_history as H
import contract_pdf_project as P
import contract_pdf_ui as PDF_UI
import contract_xlsx as XLSX
from xlsx_candidate_test import fixture as xlsx_fixture

TEXT = '联系人：程序\n联系人：程序\n审判员 周明远\n保留正文。'


class ReviewItemsHistory(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='redactor-review-history-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.sessions = self.base / 'sessions'
        self.redirects = {}
        self.old_rules = os.environ.get('CONTRACT_DESENSITIZER_RULES_DIR')
        os.environ['CONTRACT_DESENSITIZER_RULES_DIR'] = str(self.base / 'rules')
        self.start_server()

    def start_server(self):
        self.server = S.start_app_server('127.0.0.1', 0, str(self.sessions))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop_server(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=5)
        self.assertFalse(self.thread.is_alive())

    def tearDown(self):
        self.stop_server()
        if self.old_rules is None:
            os.environ.pop('CONTRACT_DESENSITIZER_RULES_DIR', None)
        else:
            os.environ['CONTRACT_DESENSITIZER_RULES_DIR'] = self.old_rules

    def request(self, method, path, body=None, status=200, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=20)
        try:
            conn.request(method, path, body, headers or {})
            response = conn.getresponse(); data = response.read()
            self.assertEqual(response.status, status, data[:700])
            return data
        finally:
            conn.close()

    def post(self, path, value, status=200):
        return json.loads(self.request('POST', path, json.dumps(value).encode(), status,
                                       {'Content-Type': 'application/json', 'X-Local-Project': '1'}))

    def upload(self, name='synthetic.txt', raw=None):
        raw = TEXT.encode() if raw is None else raw
        boundary = 'review-history-synthetic'
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="mode"\r\n\r\nredact\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="redaction_policy"\r\n\r\npreserve_transaction\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                'Content-Type: application/octet-stream\r\n\r\n').encode()
        body += raw + f'\r\n--{boundary}--\r\n'.encode()
        result = json.loads(self.request('POST', '/api/upload', body,
                              headers={'Content-Type': 'multipart/form-data; boundary=' + boundary}))
        self.assertTrue(result['ok'], result)
        self.redirects[result['sid']] = result['redirect']
        return result['sid']

    def selection(self, sid, keep_program=True):
        info = self.server.state.get(sid); items = []
        for block in info['review_payload']['blocks']:
            for mark in block.get('marks', []):
                text = block['text'][mark['s']-block['start']:mark['e']-block['start']]
                if not (keep_program and text == '程序'):
                    items.append({'type': mark['t'], 'offset': [mark['s'], mark['e']]})
        return {'enabled_types': [t['id'] for t in info['review_payload']['types']],
                'items': items, 'confirmed': True}

    def export(self, sid, keep_program=True, status=200):
        request = self.selection(sid, keep_program)
        plan = self.post('/api/export-plan/' + sid, request)
        request['selection_digest'] = plan['selection_digest']
        return self.post('/api/apply/' + sid, request, status)

    def test_01_original_upload_selection_export_and_restart(self):
        for suffix in ('.txt', '.docx'):
            with self.subTest(format=suffix):
                raw = TEXT.encode()
                if suffix == '.docx':
                    doc = Document()
                    for line in TEXT.splitlines(): doc.add_paragraph(line)
                    stream = io.BytesIO(); doc.save(stream); raw = stream.getvalue()
                sid = self.upload('synthetic' + suffix, raw)
                result = self.export(sid)
                self.assertEqual((result['applied'], result['skipped']), (1, 0))
                output = self.base / ('output' + suffix)
                output.write_bytes(self.request('GET', result['output_url']))
                text = D.load_document(str(output)).text
                self.assertEqual(text.count('程序'), 2); self.assertNotIn('周明远', text)
                first = H.load(self.sessions, sid)['exports'][0]
                self.assertEqual(first['output_sha256'], hashlib.sha256(output.read_bytes()).hexdigest())
                self.assertEqual([r['result'] for r in first['choices'] if r['value'] == '程序'],
                                 ['保留原文', '保留原文'])
                frozen = json.dumps(first, sort_keys=True)
                restored = self.export(sid, keep_program=False)
                self.assertEqual(restored['applied'], 3)
                history = H.load(self.sessions, sid)
                self.assertEqual(len(history['exports']), 2)
                self.assertEqual(json.dumps(history['exports'][0], sort_keys=True), frozen)
                self.stop_server(); self.start_server()
                Path(S.user_rules_path()).write_text(Path(S.user_rules_path()).read_text() + '\n# changed after export\n')
                page = self.request('GET', '/history/detail/' + sid).decode()
                self.assertIn('当时的脱敏选项', page); self.assertIn('保留原文', page)
                self.assertEqual(json.dumps(H.load(self.sessions, sid)['exports'][0], sort_keys=True), frozen)

    def test_02_custom_fields_and_history_html_escaping(self):
        sid = self.upload(raw=(TEXT + '\n星河测试项目').encode())
        added = self.post('/api/term/' + sid, {'action': 'add', 'scope': 'document',
            'term': {'label': '演示项目', 'values': ['星河测试项目']}})
        self.assertTrue(added['ok'], added)
        self.export(sid)
        history = H.load(self.sessions, sid)
        self.assertEqual(history['exports'][0]['custom_terms'][0]['label'], '演示项目')
        self.assertIn('演示项目', self.request('GET', '/history/detail/' + sid).decode())
        output = self.sessions / sid / 'out' / 'safe.txt'; output.write_text('safe')
        H.append(self.sessions, sid, {'filename': '<script>alert(1)</script>', 'types': [],
            'choices': [{'label': '字段', 'value': '<img src=x onerror=alert(1)>',
                         'location': '原文', 'selected': False, 'result': '保留原文'}]}, output)
        page = self.request('GET', '/history/detail/' + sid).decode()
        self.assertNotIn('<img src=x', page); self.assertIn('&lt;img src=x', page)

    def test_03_legacy_unexported_purge_and_delete(self):
        sid = self.upload()
        self.assertIn('未保存当时的选项', self.request('GET', '/history/detail/' + sid).decode())
        result = self.export(sid)
        self.assertIn('查看详情', self.request('GET', '/history').decode())
        recovery = self.sessions / sid / ('.apply-' + 'a' * 32)
        recovery.mkdir(); (recovery / '.previous-private').write_text('synthetic private recovery')
        ok, error, _ = S.purge_plaintext(str(self.sessions), sid)
        self.assertTrue(ok, error)
        self.assertFalse((self.sessions / sid / 'private/review-history.json').exists())
        self.assertFalse(recovery.exists())
        page = self.request('GET', '/history/detail/' + sid).decode()
        self.assertIn('选项快照也已清理', page); self.assertNotIn('周明远', page)
        self.assertTrue(self.request('GET', result['output_url']))
        self.assertTrue(self.post('/api/history/delete', {'sid': sid})['ok'])
        self.request('GET', '/history/detail/' + sid, status=404)

    def test_04_corrupt_history_and_path_boundaries(self):
        sid = self.upload(); self.export(sid)
        path = self.sessions / sid / 'private/review-history.json'
        old_output = next((self.sessions / sid / 'out').glob('*_脱敏.txt'))
        old_bytes = old_output.read_bytes()
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        path.write_text('{invalid')
        self.assertIn('选项记录无法读取', self.request('GET', '/history/detail/' + sid).decode())
        failed = self.export(sid, keep_program=False, status=500)
        self.assertEqual(failed['code'], 'EXPORT_HISTORY_WRITE_FAILED')
        self.assertEqual(old_output.read_bytes(), old_bytes)
        outside = self.base / 'outside'; outside.mkdir()
        alias = self.sessions / 'aaaaaaaaaaaa'; alias.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError): H.load(self.sessions, alias.name)
        with self.assertRaises(ValueError): H.load(self.sessions, '../outside')

    def test_05_snapshot_write_failure_preserves_previous_export(self):
        sid = self.upload(); result = self.export(sid)
        before = self.request('GET', result['output_url'])
        old_history = H.load(self.sessions, sid)
        with patch.object(H, 'append', side_effect=OSError('synthetic storage failure')), \
                patch.object(S.os, 'link', side_effect=OSError('synthetic filesystem without hardlinks')):
            failed = self.export(sid, keep_program=False, status=500)
        self.assertFalse(failed['ok'])
        self.assertEqual(self.request('GET', result['output_url']), before)
        self.assertEqual(H.load(self.sessions, sid), old_history)

    def test_06_excel_export_records_cell_choices(self):
        sid = self.upload('synthetic.xlsx', xlsx_fixture())
        fields = self.server.state.get(sid)['xlsx_review']['fields']
        field = next(row for row in fields if row['text'] == '13800138000')
        result = self.post('/api/xlsx/export/' + sid,
                           {'edits': {field['id']: '[电话]'}, 'acknowledged': True})
        self.assertTrue(result['ok'], result)
        history = H.load(self.sessions, sid)['exports'][0]
        chosen = [row for row in history['choices'] if row['selected']]
        self.assertEqual(len(chosen), 1); self.assertIn('A1', chosen[0]['location'])
        self.assertIn('已修改', self.request('GET', '/history/detail/' + sid).decode())
        self.assertIn('脱敏稿', self.request('GET', '/history').decode())
        self.assertTrue(self.request('GET', result['url']))

    def pdf_fixture(self):
        # Synthetic review text and coordinates, not an OCR recognition claim.
        source = self.base / 'synthetic.pdf'
        image = Image.new('RGB', (600, 180), 'white')
        image.save(source, 'PDF', save_all=True, append_images=[image], resolution=72)
        sid = 'bbbbbbbbbbbb'
        snapshot = D.build_rules_snapshot(S.user_rules_path())
        P.create(self.sessions, sid, source, source.name, rules_snapshot=snapshot)
        project = P.load(self.sessions, sid)
        blocks = [D.Block('联系人：程序\n审判员 周明远', page=page,
            word_boxes=[D.WordBox(i, i+1, i*12, 20, (i+1)*12, 32)
                        for i in range(len('联系人：程序\n审判员 周明远'))]) for page in (1, 2)]
        for block in blocks: block.ocr_geometry = 'character'
        found, numbers, stats = P._suggestions(D.Document('synthetic.pdf', 'pdf', blocks),
            'contract', [], pages=project['pages'])
        for index, row in enumerate(found): row['id'] = 'synthetic-' + str(index)
        project.update(candidates=found, unlocated_candidates=[], numbers=numbers, scan_stats=stats, stage='review')
        for page in project['pages']:
            page.update(stage='ready', reviewed=True, ocr='text', ocr_supplement='complete', pixel_status='empty')
        P._auto_disposition(project); P.save(self.sessions, sid, project)
        return sid

    def test_07_pdf_same_value_batch_undo_and_export_snapshot(self):
        sid = self.pdf_fixture(); original = P.load(self.sessions, sid)
        people = [row for row in original['candidates'] if row['value'] == '程序']
        self.assertEqual(len(people), 2)
        update = {'action': 'same-value-choice', 'type': 'PERSON_NAME', 'value': '程序',
                  'selected': False, 'revision': original['revision']}
        response = self.post('/api/pdf/update/' + sid, update)
        self.assertTrue(response['ok'], response)
        project = P.load(self.sessions, sid)
        self.assertTrue(all(row.get('user_choice') == 'keep' for row in project['candidates'] if row['value'] == '程序'))
        self.assertTrue(all(row.get('user_choice') != 'keep' for row in project['candidates'] if row['value'] == '周明远'))
        self.post('/api/pdf/update/' + sid, {'action': 'undo', 'page': 1, 'revision': project['revision']})
        project = P.load(self.sessions, sid)
        self.assertFalse(any(row.get('user_choice') == 'keep' for row in project['candidates']))
        update['revision'] = project['revision']; self.post('/api/pdf/update/' + sid, update)
        result = self.post('/api/pdf/export/' + sid, {'confirm': True})
        self.assertTrue(result['ok'], result)
        saved = H.load(self.sessions, sid)['exports'][0]
        self.assertEqual([r['result'] for r in saved['choices'] if r['value'] == '程序'], ['保留原文', '保留原文'])
        self.assertIn('第2页', self.request('GET', '/history/detail/' + sid).decode())

    def test_08_generated_ui_scripts_parse(self):
        sid = self.upload()
        for suffix in ('.txt', '.docx'):
            detail = S.build_history_detail_page({'history': {'exports': [{
                'format': suffix, 'options': {'comment_mode': 'redact_preserve'}, 'choices': []}]}}).decode()
            self.assertEqual('批注处理' in detail, suffix == '.docx')
        pages = [self.request('GET', self.redirects[sid]).decode(), PDF_UI.page(sid).decode()]
        for html in pages:
            for script in re.findall(r'<script(?:\s[^>]*)?>(.*?)</script>', html, re.S):
                if script.lstrip().startswith('{'): continue
                result = subprocess.run(['node', '--check'], input=script, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr[-1000:])

    def test_09_counts_follow_positions_not_type_defaults(self):
        sid = self.upload()
        html = self.request('GET', self.redirects[sid]).decode()
        function = 'function reviewSelectionSummary(){' + html.split(
            'function reviewSelectionSummary(){', 1)[1].split('\n}\n', 1)[0] + '\n}'
        payload = self.server.state.get(sid)['review_payload']
        script = """
const vm=require('node:vm'),assert=require('node:assert/strict');
const c={DATA:PAYLOAD,itemEnabled:new Map(),commentMode:'redact_preserve',
 externalTargets:[],externalRelationshipAction:'remove'};
vm.createContext(c);vm.runInContext(FUNCTION,c);
const summary=()=>JSON.parse(JSON.stringify(c.reviewSelectionSummary()));
assert.deepEqual(summary(),{total:0,types:0});
let first;
c.DATA.blocks.forEach((b,bi)=>(b.marks||[]).forEach((m,mi)=>{if(!first)first={b,m,key:bi+':'+mi}}));
c.itemEnabled.set(first.key,true);
assert.deepEqual(summary(),{total:1,types:1});
first.m.rewrite_blocked=true;assert.deepEqual(summary(),{total:0,types:0});
first.m.rewrite_blocked=false;first.b.kind='comment_body';c.commentMode='preserve_unredacted';
assert.deepEqual(summary(),{total:0,types:0});
c.itemEnabled.clear();c.externalTargets=[{type:'EMAIL'}];c.itemEnabled.set('external:0',true);
assert.deepEqual(summary(),{total:0,types:0});
c.externalRelationshipAction='preserve';assert.deepEqual(summary(),{total:1,types:1});
""".replace('PAYLOAD', json.dumps(payload, ensure_ascii=False)).replace('FUNCTION', json.dumps(function))
        result = subprocess.run(['node'], input=script, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr[-1000:])


if __name__ == '__main__':
    unittest.main()
