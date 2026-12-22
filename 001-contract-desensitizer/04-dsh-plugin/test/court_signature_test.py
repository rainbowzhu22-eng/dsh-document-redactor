"""REDACT-ITER-035: court signatures, original offsets and actual local export."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest

from docx import Document
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'package/core' if (ROOT / 'package/core').is_dir() else ROOT / 'core'
sys.path.insert(0, str(CORE / 'scripts'))
import contract_sensitive_detector as D
import contract_pdf_project as P
import contract_app_server as S


def scan(text, **settings):
    doc = D.Document('synthetic-signature.txt', 'txt', [D.Block(text)])
    return [c for c in D.DetectorEngine(D.Settings(**settings)).scan_document(doc)
            if c.type_id == 'PERSON_NAME']


class CourtSignatures(unittest.TestCase):
    def test_01_original_reproduction_inputs(self):
        for text, expected in (
                ('联系人：周明远', '周明远'),
                ('审判员 周明远', '周明远'),
                ('审 判 员    周明远', '周明远'),
                ('审判长：周明远', '周明远'),
                ('书记员 王若安', '王若安'),
                ('书 记 员    王 若 安', '王若安')):
            with self.subTest(text=text):
                found = scan(text)
                self.assertEqual([D._norm_key(c.value) for c in found], [expected])
                occurrence = found[0].occurrences[0]
                self.assertEqual(D._norm_key(text[occurrence.start:occurrence.end]), expected)
                self.assertGreaterEqual(found[0].confidence, 0.7)

    def test_02_spacing_fullwidth_and_compound_surnames(self):
        for text, name in (
                ('审\u3000判\u3000员\t周\u3000明\u3000远', '周明远'),
                ('书\u00a0记\u00a0员：王\u00a0若\u00a0安', '王若安'),
                ('审 判 长 欧 阳 若 安', '欧阳若安'),
                ('审判长：司 马 宁', '司马宁'),
                ('书记员王若安', '王若安')):
            with self.subTest(text=text):
                self.assertEqual([D._norm_key(c.value) for c in scan(text)], [name])

    def test_03_original_ranges_and_same_person_grouping(self):
        text = '法院落款\n审\u3000判\u3000员\u3000周\u3000明\u3000远\n审判长：周明远\n书记员 王若安'
        found = scan(text)
        person = next(c for c in found if D._norm_key(c.value) == '周明远')
        self.assertEqual(len(person.occurrences), 2)
        self.assertEqual([text[o.start:o.end] for o in person.occurrences],
                         ['周\u3000明\u3000远', '周明远'])
        for c in found:
            for o in c.occurrences:
                self.assertEqual(text[o.start:o.end], o.text)
                self.assertEqual(o.local_end - o.local_start, len(o.text))

    def test_04_role_and_procedural_words_are_not_names(self):
        for text in ('审判程序依法进行。', '书记员负责记录', '书记员：程序',
                     '书 记 员：程 序', '审判员：记录', '审判员：公司',
                     '审判员负责本案审判工作。', '书记员 程序 记录'):
            with self.subTest(text=text):
                self.assertEqual(scan(text, retain_low_confidence=True), [])

    def test_05_neighbouring_roles_and_physical_line_boundaries(self):
        text = '审判员 周明远    书记员 王若安\n审\n判\n员 无姓名'
        found = scan(text)
        self.assertEqual({D._norm_key(c.value) for c in found}, {'周明远', '王若安'})
        self.assertTrue(all('\n' not in o.text for c in found for o in c.occurrences))
        self.assertEqual(scan('审 判 员\n程序正常'), [])

    def test_06_type_controls_and_allowlist_still_apply(self):
        text = '审判员 周 明 远'
        self.assertEqual(scan(text, disabled={'PERSON_NAME'}), [])
        self.assertEqual(scan(text, allowlist={'周明远'}), [])
        self.assertEqual([c.value for c in scan('联系人：王若安')], ['王若安'])

    def test_07_pdf_geometry_and_pixel_replacement(self):
        # Synthetic character geometry tests offsets; it does not simulate OCR recognition.
        text = '书 记 员    王 若 安'
        start = text.index('王')
        boxes = [D.WordBox(i, i + 1, i * 12, 20, (i + 1) * 12, 32)
                 for i in range(len(text))]
        block = D.Block(text, page=1, word_boxes=boxes)
        block.ocr_geometry = 'character'
        doc = D.Document('synthetic.pdf', 'pdf', [block])
        found, _, _ = P._suggestions(doc, 'contract', [],
                                    pages=[dict(page=1, width=600, height=80)])
        people = [c for c in found if c['type'] == 'PERSON_NAME']
        self.assertEqual(len(people), 1)
        self.assertEqual(people[0]['bbox'], [start * 12, 20, len(text) * 12, 32])
        image = Image.new('RGB', (1200, 160), 'white')
        draw = ImageDraw.Draw(image)
        role_box = (0, 40, (start - 2) * 24, 63)
        name_box = (start * 24, 40, len(text) * 24 - 1, 63)
        draw.rectangle(role_box, fill=(10, 80, 150))
        draw.rectangle(name_box, fill=(220, 20, 20))
        before = image.crop(role_box).tobytes()
        P._redact_image(image, people, [])
        self.assertEqual(image.crop(role_box).tobytes(), before)
        self.assertNotIn((220, 20, 20), set(image.crop(name_box).getdata()))

    def test_08_formal_docx_upload_review_export_and_download(self):
        with tempfile.TemporaryDirectory(prefix='court-signature-') as temporary:
            work = Path(temporary)
            source = work / 'synthetic-judgment.docx'
            doc = Document()
            doc.add_paragraph('法院落款合成测试（虚构）')
            paragraph = doc.add_paragraph()
            for part in ('审 判 员\u3000', '周', ' ', '明', ' ', '远'):
                paragraph.add_run(part)
            doc.add_paragraph('二〇二六年十二月十三日')
            doc.add_paragraph('书 记 员\u3000王 若 安')
            doc.add_paragraph('本件与原本核对无异；程序依法进行。')
            doc.save(source)
            source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
            old_rules = os.environ.get('CONTRACT_DESENSITIZER_RULES_DIR')
            os.environ['CONTRACT_DESENSITIZER_RULES_DIR'] = str(work / 'rules')
            server = None
            thread = None
            try:
                server = S.start_app_server('127.0.0.1', 0, str(work / 'sessions'))
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()

                def request(method, path, body=None, headers=None):
                    conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=15)
                    try:
                        conn.request(method, path, body, headers or {})
                        response = conn.getresponse()
                        content = response.read()
                        self.assertEqual(response.status, 200, content[:600])
                        return content
                    finally:
                        conn.close()

                boundary = 'court-signature-fixture'
                body = b''
                for name, value in [('mode', 'redact'), ('redaction_policy', 'preserve_transaction')]:
                    body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
                             f'\r\n\r\n{value}\r\n').encode()
                body += (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                         'filename="synthetic-judgment.docx"\r\nContent-Type: '
                         'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
                         '\r\n\r\n').encode() + source.read_bytes() + f'\r\n--{boundary}--\r\n'.encode()
                uploaded = json.loads(request('POST', '/api/upload', body,
                    {'Content-Type': 'multipart/form-data; boundary=' + boundary}))
                self.assertTrue(uploaded['ok'], uploaded)
                sid = uploaded['sid']
                review = request('GET', uploaded['redirect']).decode()
                self.assertIn('自然人姓名', review)
                payload = server.state.get(sid)['review_payload']
                person_marks = [m for b in payload['blocks'] for m in b.get('marks', [])
                                if m['t'] == 'PERSON_NAME']
                self.assertEqual(len(person_marks), 2)
                selection = {'enabled_types': ['PERSON_NAME'], 'confirmed': True}
                headers = {'Content-Type': 'application/json'}
                plan = json.loads(request('POST', '/api/export-plan/' + sid,
                                          json.dumps(selection).encode(), headers))
                selection['selection_digest'] = plan['selection_digest']
                exported = json.loads(request('POST', '/api/apply/' + sid,
                                              json.dumps(selection).encode(), headers))
                self.assertTrue(exported['ok'], exported)
                self.assertEqual((exported['applied'], exported['skipped']), (2, 0))
                result = work / 'exported.docx'
                result.write_bytes(request('GET', exported['output_url']))
                output = D.load_document(str(result)).text
                self.assertNotIn('周明远', D._norm_key(output))
                self.assertNotIn('王若安', D._norm_key(output))
                self.assertEqual(output.count('[自然人姓名#'), 2)
                for preserved in ('审 判 员', '书 记 员', '二〇二六年十二月十三日',
                                  '本件与原本核对无异；程序依法进行。'):
                    self.assertIn(preserved, output)
                self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), source_hash)
                artifact_dir = os.environ.get('COURT_SIGNATURE_ARTIFACT_DIR')
                if artifact_dir:
                    target = Path(artifact_dir)
                    target.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target / source.name)
                    shutil.copy2(result, target / result.name)
                    (target / 'exported.mapping.json').write_bytes(request('GET', exported['mapping_url']))
                    (target / 'http-result.json').write_text(json.dumps({
                        'upload': uploaded, 'export': exported, 'person_marks': len(person_marks),
                        'source_unchanged': True}, ensure_ascii=False, indent=2) + '\n')
            finally:
                if server is not None:
                    server.shutdown()
                    server.server_close()
                if thread is not None:
                    thread.join(timeout=5)
                    self.assertFalse(thread.is_alive())
                if old_rules is None:
                    os.environ.pop('CONTRACT_DESENSITIZER_RULES_DIR', None)
                else:
                    os.environ['CONTRACT_DESENSITIZER_RULES_DIR'] = old_rules


if __name__ == '__main__':
    unittest.main()
