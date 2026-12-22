"""Real DOCX export/restore for static layout inside Word content controls."""
from pathlib import Path
import tempfile
import unittest
import zipfile

from docx import Document
from docx.enum.section import WD_SECTION_START
from lxml import etree as E

import content_controls_test as C

R, X, D, W, TOKEN = C.R, C.X, C.D, C.W, C.TOKEN
LAYOUT_TAGS = ('lastRenderedPageBreak', 'sectPr', 'tblPrEx', 'tblpPr', 'tblOverlap')


def read_part(path, part='word/document.xml'):
    with zipfile.ZipFile(path) as package:
        return E.fromstring(package.read(part))


def write_part(path, root, part='word/document.xml'):
    with zipfile.ZipFile(path) as package:
        data = {n: package.read(n) for n in package.namelist()}
    data[part] = E.tostring(root)
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as package:
        for name, value in data.items():
            package.writestr(name, value)


def make_fixture(path, mode='combined', *, nested=False, location='body'):
    doc = Document()
    if location == 'header':
        paragraph = doc.sections[0].header.paragraphs[0]
        part = 'word/header1.xml'
    else:
        paragraph = doc.add_paragraph()
        part = 'word/document.xml'
    paragraph.add_run('甲方：')
    run = paragraph.add_run(TOKEN[:10])
    run.bold = True
    if mode in ('page_break', 'combined'):
        E.SubElement(run._r, W + 'lastRenderedPageBreak')
    paragraph.add_run(TOKEN[10:])
    paragraph.add_run('；金额1200元，日期2026年12月21日。')
    if mode in ('section', 'combined'):
        doc.add_section(WD_SECTION_START.CONTINUOUS)
        doc.add_paragraph('后节正文保持完整。')
    if mode in ('table_exceptions', 'floating_table', 'combined'):
        table = doc.add_table(rows=1, cols=2)
        table.style = 'Table Grid'
        table.cell(0, 0).text = '普通表格'
        table.cell(0, 1).text = '保留内容'
        if mode in ('table_exceptions', 'combined'):
            exceptions = E.Element(W + 'tblPrEx')
            table.rows[0]._tr.insert(0, exceptions)
            width = E.SubElement(exceptions, W + 'tblW')
            width.set(W + 'w', '7200'); width.set(W + 'type', 'dxa')
            borders = E.SubElement(exceptions, W + 'tblBorders')
            edge = E.SubElement(borders, W + 'top')
            edge.set(W + 'val', 'single'); edge.set(W + 'sz', '8')
        if mode in ('floating_table', 'combined'):
            position = E.SubElement(table._tbl.tblPr, W + 'tblpPr')
            position.set(W + 'horzAnchor', 'margin')
            position.set(W + 'vertAnchor', 'text')
            position.set(W + 'tblpX', '0'); position.set(W + 'tblpY', '0')
            overlap = E.SubElement(table._tbl.tblPr, W + 'tblOverlap')
            overlap.set(W + 'val', 'never')
    doc.save(path)
    root = read_part(path, part)
    container = root.find(W + 'body') if location == 'body' else root
    items = [item for item in container if item.tag != W + 'sectPr']
    outer = E.Element(W + 'sdt')
    E.SubElement(E.SubElement(outer, W + 'sdtPr'), W + 'richText')
    content = E.SubElement(outer, W + 'sdtContent')
    for item in items:
        content.append(item)
    if nested:
        outer = C.control(outer, 'docPartObj')
    container.insert(0, outer)
    write_part(path, root, part)
    return part


def layout_snapshot(path, part):
    root = read_part(path, part)
    return {tag: [E.tostring(n, method='c14n', exclusive=True)
                  for n in root.iter(W + tag)] for tag in LAYOUT_TAGS}


class ControlLayout(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='redaction-control-layout-')
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.helper = C.ContentControls()
        self.helper.work = self.work

    def roundtrip(self, mode, *, nested=False, location='body'):
        source = self.work / 'source.docx'
        part = make_fixture(source, mode, nested=nested, location=location)
        original = source.read_bytes()
        before = layout_snapshot(source, part)
        result = self.helper.roundtrip(source)
        self.assertEqual(result['skipped'], 0)
        self.assertEqual(before, layout_snapshot(result['output'], part))
        self.assertEqual(before, layout_snapshot(self.work / 'restored.docx', part))
        redacted = D.load_document(result['output'], include_headers=True)
        text = '\n'.join(b.text for b in redacted.blocks)
        self.assertIn('金额1200元，日期2026年12月21日。', text)
        source_text = '\n'.join(b.text for b in D.load_document(str(source), include_headers=True).blocks)
        restored_text = '\n'.join(b.text for b in D.load_document(str(self.work / 'restored.docx'), include_headers=True).blocks)
        self.assertEqual(source_text, restored_text)
        with zipfile.ZipFile(result['output']) as package:
            for name in package.namelist():
                if name.endswith('.xml'):
                    root = E.fromstring(package.read(name))
                    self.assertNotIn(TOKEN, ''.join(root.itertext()), name)
        self.assertEqual(source.read_bytes(), original)
        return source, part

    def test_static_layout_exports_and_restores(self):
        for mode in ('page_break', 'section', 'table_exceptions', 'floating_table'):
            with self.subTest(mode=mode):
                self.roundtrip(mode)

    def test_combined_nested_control_keeps_layout(self):
        self.roundtrip('combined', nested=True)

    def test_header_page_marker_keeps_text_positions(self):
        self.roundtrip('page_break', location='header')

    def test_unknown_objects_inside_layout_are_not_exempt(self):
        for mode, parent_tag in (('section', 'sectPr'),
                                 ('table_exceptions', 'tblPrEx'),
                                 ('page_break', 'lastRenderedPageBreak')):
            with self.subTest(mode=mode):
                source = self.work / 'source.docx'
                part = make_fixture(source, mode)
                root = read_part(source, part)
                E.SubElement(next(root.iter(W + parent_tag)), W + 'secretCache').text = TOKEN
                write_part(source, root, part)
                before = source.read_bytes()
                old = self.work / 'redacted.docx'
                old.write_bytes(b'previous export')
                with self.assertRaises(ValueError):
                    self.helper.export(source)
                self.assertEqual(source.read_bytes(), before)
                self.assertEqual(old.read_bytes(), b'previous export')

    def test_sensitive_layout_attributes_and_binding_stay_blocked(self):
        for mode in ('binding', 'relationship', 'attribute', 'field', 'hidden'):
            with self.subTest(mode=mode):
                source = self.work / 'source.docx'
                part = make_fixture(source, 'combined')
                root = read_part(source, part)
                if mode == 'binding':
                    E.SubElement(root.find('.//' + W + 'sdtPr'), W + 'dataBinding')
                elif mode == 'relationship':
                    next(root.iter(W + 'sectPr')).set(R._R + 'id', 'rIdUnknown')
                elif mode == 'attribute':
                    next(root.iter(W + 'pgSz')).set(W + 'private', TOKEN)
                elif mode == 'field':
                    fld = E.SubElement(next(root.iter(W + 'p')), W + 'fldSimple')
                    fld.set(W + 'instr', ' INCLUDETEXT "private.docx" ')
                else:
                    # Selected text in a hidden run is already scanned/replaced
                    # by the engine. The unsupported case is hidden formatting
                    # outside a text-bearing run, as guarded by clean_docx.
                    paragraph = next(root.iter(W + 'p'))
                    ppr = paragraph.find(W + 'pPr')
                    if ppr is None:
                        ppr = E.Element(W + 'pPr'); paragraph.insert(0, ppr)
                    props = E.SubElement(ppr, W + 'rPr')
                    E.SubElement(props, W + 'vanish')
                write_part(source, root, part)
                before = source.read_bytes()
                old = self.work / 'redacted.docx'
                old.write_bytes(b'previous export')
                with self.assertRaises(ValueError):
                    self.helper.export(source)
                self.assertEqual(source.read_bytes(), before)
                self.assertEqual(old.read_bytes(), b'previous export')

    def test_selected_hidden_run_is_still_redacted(self):
        source = self.work / 'source.docx'
        part = make_fixture(source, 'page_break')
        root = read_part(source, part)
        run = next(node for node in root.iter(W + 'r')
                   if any(TOKEN[:10] in (t.text or '') for t in node.iter(W + 't')))
        props = run.find(W + 'rPr')
        E.SubElement(props, W + 'vanish')
        write_part(source, root, part)
        self.helper.roundtrip(source)

    def test_layout_wrong_context_extra_text_and_private_node_names_are_rejected(self):
        for mode in ('wrong_parent', 'tail', 'marker_attribute', 'private_name'):
            with self.subTest(mode=mode):
                source = self.work / 'source.docx'
                part = make_fixture(source, 'page_break')
                root = read_part(source, part)
                marker = next(root.iter(W + 'lastRenderedPageBreak'))
                if mode == 'wrong_parent':
                    next(root.iter(W + 'p')).append(marker)
                elif mode == 'tail':
                    marker.tail = TOKEN
                elif mode == 'marker_attribute':
                    marker.set(W + 'private', TOKEN)
                else:
                    marker.tag = W + TOKEN
                write_part(source, root, part)
                with self.assertRaises(ValueError) as caught:
                    self.helper.export(source)
                self.assertNotIn(TOKEN, str(caught.exception))

    def test_known_unsupported_node_diagnostic_identifies_structure_only(self):
        source = self.work / 'source.docx'
        part = make_fixture(source, 'page_break')
        root = read_part(source, part)
        field = E.SubElement(next(root.iter(W + 'p')), W + 'fldSimple')
        field.set(W + 'instr', ' INCLUDETEXT "' + TOKEN + '" ')
        error = R._content_control_error(part, root)
        self.assertIn('w:fldSimple', str(error))
        self.assertNotIn(TOKEN, str(error))


if __name__ == '__main__':
    unittest.main()
