"""Drawing alternative text: detect, rewrite, validate and strictly restore."""
import hashlib
import io
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import zipfile

from docx import Document
from lxml import etree as E
from PIL import Image
import content_controls_test as C
from content_control_layout_test import read_part, write_part
import contract_docx_revisions as V

PIC = '{http://schemas.openxmlformats.org/drawingml/2006/picture}'
TOKEN = C.TOKEN


def fixture(path, *, header=False, body_token=True):
    doc = Document()
    doc.add_paragraph(('甲方：' + TOKEN) if body_token else '普通正文保持完整。')
    image = io.BytesIO()
    Image.new('RGB', (8, 8), 'white').save(image, format='PNG'); image.seek(0)
    owner = doc.sections[0].header if header else doc
    owner.add_paragraph().add_run().add_picture(image)
    doc.save(path)
    part = 'word/header1.xml' if header else 'word/document.xml'
    root = read_part(path, part)
    node = next(root.iter(PIC + 'cNvPr'))
    node.set('descr', TOKEN + ' 的图片说明')
    node.set('title', '标题 ' + TOKEN)
    write_part(path, root, part)
    return part


def media(path):
    with zipfile.ZipFile(path) as z:
        return {n: hashlib.sha256(z.read(n)).hexdigest()
                for n in z.namelist() if n.startswith('word/media/')}


class DrawingMetadata(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='redaction-drawing-metadata-')
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.helper = C.ContentControls(); self.helper.work = self.work

    def test_picture_description_and_title_export_and_restore(self):
        for header, body_token in ((False, True), (True, True), (False, False)):
            with self.subTest(header=header, body_token=body_token):
                source = self.work / 'source.docx'
                part = fixture(source, header=header, body_token=body_token)
                before = source.read_bytes()
                original = read_part(source, part)
                result = self.helper.export(source)
                self.assertEqual(result['applied'], 3 if body_token else 2)
                self.assertEqual(result['skipped'], 0)
                with zipfile.ZipFile(result['output']) as z:
                    for name in z.namelist():
                        if name.endswith('.xml'):
                            self.assertNotIn(TOKEN.encode(), z.read(name), name)
                self.assertEqual(media(source), media(result['output']))
                restored = self.work / 'restored.docx'
                C.X.restore_file(result['output'], result['mapping'], str(restored), write_log=False)
                restored_node = next(read_part(restored, part).iter(PIC + 'cNvPr'))
                source_node = next(original.iter(PIC + 'cNvPr'))
                self.assertEqual(dict(source_node.attrib), dict(restored_node.attrib))
                self.assertEqual(media(source), media(restored))
                self.assertEqual(before, source.read_bytes())

    def test_only_fixed_metadata_vocabulary_is_supported(self):
        namespaces = [
            ('http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing', 'docPr'),
            ('http://schemas.openxmlformats.org/drawingml/2006/picture', 'cNvPr'),
            ('http://schemas.microsoft.com/office/word/2010/wordprocessingShape', 'cNvPr'),
            ('http://schemas.microsoft.com/office/word/2010/wordprocessingGroup', 'cNvPr'),
        ]
        for namespace, tag in namespaces:
            with self.subTest(namespace=namespace):
                path = self.work / 'metadata.docx'
                root = E.Element(C.W + 'document', nsmap={'w': C.W[1:-1]})
                body = E.SubElement(root, C.W + 'body')
                node = E.SubElement(body, '{' + namespace + '}' + tag, nsmap={'local': namespace})
                node.set('id', '7'); node.set('name', 'synthetic')
                node.set('descr', TOKEN); node.set('title', TOKEN)
                with zipfile.ZipFile(path, 'w') as z:
                    z.writestr('word/document.xml', E.tostring(root))
                rows = V.read_docx_readable_attribute_targets(str(path))
                self.assertEqual(len(rows), 2)
                ops = [SimpleNamespace(target=dict(row, kind='docx_readable_attribute'),
                       local_start=0, local_end=len(TOKEN), value=TOKEN, replacement='[测试#1]') for row in rows]
                self.assertEqual(V.rewrite_docx_readable_attribute_targets(str(path), ops)['applied'], 2)
                records = [dict(op.target, original=TOKEN, order=op.target['output_order']) for op in ops]
                self.assertEqual(V.restore_docx_readable_attribute_targets(str(path), records)['applied'], 2)
                self.assertEqual([r['value'] for r in V.read_docx_readable_attribute_targets(str(path))], [TOKEN, TOKEN])

    def test_unknown_namespace_and_name_attribute_are_not_ignored(self):
        for mode in ('namespace', 'name'):
            with self.subTest(mode=mode):
                source = self.work / 'source.docx'
                part = fixture(source)
                root = read_part(source, part)
                node = next(root.iter(PIC + 'cNvPr'))
                if mode == 'namespace':
                    node.tag = '{urn:synthetic-unknown}' + 'cNvPr'
                else:
                    node.set('name', TOKEN)
                write_part(source, root, part)
                before = source.read_bytes()
                old = self.work / 'redacted.docx'; old.write_bytes(b'previous export')
                with self.assertRaises(ValueError):
                    self.helper.export(source)
                self.assertEqual(before, source.read_bytes())
                self.assertEqual(old.read_bytes(), b'previous export')

    def test_changed_metadata_structure_cannot_be_restored(self):
        source = self.work / 'source.docx'
        part = fixture(source)
        result = self.helper.export(source)
        root = read_part(result['output'], part)
        next(root.iter(PIC + 'cNvPr')).set('id', '999')
        write_part(result['output'], root, part)
        before = Path(result['output']).read_bytes()
        with self.assertRaisesRegex(RuntimeError, '摘要不一致'):
            C.X.restore_file(result['output'], result['mapping'], str(self.work / 'restored.docx'), write_log=False)
        self.assertEqual(before, Path(result['output']).read_bytes())


if __name__ == '__main__':
    unittest.main()
