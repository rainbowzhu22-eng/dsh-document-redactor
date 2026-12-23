"""042: real HTTP formula exports, snapshots, safe failures, version and events."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.parse import quote

import review_items_history_test as harness
import contract_app_server as S
import contract_review_history as H
from contract_xlsx import Workbook
from xlsx_candidate_test import fixture


def export_request(test, sid):
    fields = test.server.state.get(sid)['xlsx_review']['fields']
    edits = {str(f['id']): f['suggestion'] for f in fields if f.get('suggestion')}
    return {'edits': edits, 'acknowledged': True}


class XlsxExportHistoryTest(unittest.TestCase):
    setUp = harness.ReviewItemsHistory.setUp
    tearDown = harness.ReviewItemsHistory.tearDown
    start_server = harness.ReviewItemsHistory.start_server
    stop_server = harness.ReviewItemsHistory.stop_server
    request = harness.ReviewItemsHistory.request
    post = harness.ReviewItemsHistory.post
    upload = harness.ReviewItemsHistory.upload


    def test_formula_export_history_download_and_restart(self):
        original = fixture('明细!A1')
        sid = self.upload('formula.xlsx', original)
        result = self.post('/api/xlsx/export/' + sid, export_request(self, sid))
        self.assertTrue(result['ok'], result)
        raw = self.request('GET', result['url'])
        book = Workbook(raw)
        self.assertEqual(len(book.formulas), 2)
        self.assertTrue(all(cache is None for _, _, _, cache in book.formulas))
        saved = H.load(self.sessions, sid)['exports'][0]
        self.assertEqual(saved['options']['policy'], 'preserve_transaction')
        self.assertEqual(saved['output_sha256'], hashlib.sha256(raw).hexdigest())
        formulas = [x for x in saved['choices'] if x['type'] == 'XLSX_FORMULA']
        self.assertEqual([x['location'] for x in formulas], ['汇总!A1', '汇总!B1'])
        self.assertTrue(all(x['result'] == '保留公式，打开后重算' for x in formulas))
        self.assertEqual((self.sessions / sid / 'formula.xlsx').read_bytes(), original)
        self.stop_server(); self.start_server()
        page = self.request('GET', '/history/detail/' + sid).decode()
        self.assertIn('保留公式', page)
        self.assertNotIn('未保存当时的选项', page)
        self.assertEqual(self.request('GET', '/history/download/' + sid + '/' + quote(saved['output_name'])), raw)


    def test_demo_amount_formula_snapshot_retains_linked_cells(self):
        sid = self.upload('amounts.xlsx', fixture('明细!A1'))
        request = export_request(self, sid)
        request['amount_targets'] = [['汇总', 'B1']]
        preview = self.post('/api/xlsx/export/' + sid, dict(request, plan_only=True))
        request['amount_plan_id'] = preview['amount_plan']['id']
        result = self.post('/api/xlsx/export/' + sid, request)
        self.assertTrue(result['ok'], result)
        saved = H.load(self.sessions, sid)['exports'][0]
        linked = next(x for x in saved['choices'] if x['location'] == '汇总!B1')
        self.assertTrue(linked['selected'])
        self.assertEqual(linked['result'], '已脱敏金额，保留公式')
        self.assertIn(['汇总', 'B1'], saved['options']['amount_locations'])
        self.assertEqual(len(Workbook(self.request('GET', result['url'])).formulas), 2)


    def test_snapshot_failure_returns_json_without_new_orphan_and_logs_no_text(self):
        sid = self.upload('private-synthetic.xlsx', fixture('明细!A1'))
        with patch.object(H, 'excel', side_effect=KeyError('PRIVATE_VALUE_MUST_NOT_BE_LOGGED')):
            result = self.post('/api/xlsx/export/' + sid, export_request(self, sid), status=500)
        self.assertEqual(result['code'], 'EXPORT_HISTORY_WRITE_FAILED')
        self.assertFalse(list((self.sessions / sid / 'out').glob('*')))
        log = (self.sessions / 'service-events.jsonl').read_text()
        rows = [json.loads(line) for line in log.splitlines()]
        failed = next(x for x in rows if x.get('phase') == 'save-failed')
        self.assertEqual(failed['error_type'], 'KeyError')
        self.assertEqual(failed['sid'], sid)
        self.assertTrue(any(x.get('status') == 500 and x.get('request_id') == failed['request_id'] for x in rows))
        for text in ['PRIVATE_VALUE_MUST_NOT_BE_LOGGED', '13800138000', 'private-synthetic.xlsx']:
            self.assertNotIn(text, log)


    def test_history_storage_failure_preserves_previous_export(self):
        sid = self.upload('formula.xlsx', fixture('明细!A1'))
        request = export_request(self, sid)
        result = self.post('/api/xlsx/export/' + sid, request)
        raw = self.request('GET', result['url'])
        old_history = H.load(self.sessions, sid)
        old_files = {x.name for x in (self.sessions / sid / 'out').iterdir()}
        for error in [OSError('private storage detail'), RuntimeError('private runtime detail')]:
            with self.subTest(error=type(error).__name__), patch.object(H, 'append', side_effect=error):
                result = self.post('/api/xlsx/export/' + sid, request, status=500)
                self.assertFalse(result['ok'])
                self.assertEqual(H.load(self.sessions, sid), old_history)
                self.assertEqual({x.name for x in (self.sessions / sid / 'out').iterdir()}, old_files)
        self.assertEqual((self.sessions / sid / 'out' / old_history['exports'][0]['output_name']).read_bytes(), raw)


    def test_version_health_state_and_success_events_match_package(self):
        version = json.loads((Path(S.__file__).resolve().parents[2] / 'package.json').read_text())['version']
        health = json.loads(self.request('GET', '/health'))
        self.assertEqual(health['version'], version)
        self.assertEqual(json.loads((self.sessions / 'service-state.json').read_text())['version'], version)
        sid = self.upload('formula.xlsx', fixture('明细!A1'))
        self.post('/api/xlsx/export/' + sid, export_request(self, sid))
        rows = [json.loads(line) for line in (self.sessions / 'service-events.jsonl').read_text().splitlines()]
        events = [x for x in rows if x.get('operation') == 'xlsx-export']
        self.assertEqual([x['phase'] for x in events], ['export-started', 'workbook-generated',
            'history-prepared', 'output-written', 'history-saved', 'response-sent'])
        self.assertEqual(events[-1]['status'], 200)
        self.assertEqual(len({x['request_id'] for x in events}), 1)


    def test_marker_removal_failure_does_not_commit_dangling_history(self):
        sid = self.upload('formula.xlsx', fixture('明细!A1'))
        request = export_request(self, sid)
        self.post('/api/xlsx/export/' + sid, request)
        before = H.load(self.sessions, sid)
        old_unlink = Path.unlink
        def fail_marker(path, *args, **kwargs):
            if path.name == H.PRIVATE_CLEARED:
                raise PermissionError('synthetic marker failure')
            return old_unlink(path, *args, **kwargs)
        with patch.object(Path, 'unlink', fail_marker):
            self.post('/api/xlsx/export/' + sid, request, status=500)
        self.assertEqual(H.load(self.sessions, sid), before)
        self.assertEqual(len(list((self.sessions / sid / 'out').glob('*.xlsx'))), 1)



if __name__ == "__main__":
    unittest.main()
