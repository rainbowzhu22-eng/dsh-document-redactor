"""REDACT-ITER-038: same-page case numbers, exact spans and safe line boundaries."""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'core/scripts'))
import contract_sensitive_detector as D
import contract_review_ext as R
import contract_pdf_project as P

NUMBER = '（2024）苏0102民初728号'


def block(text, page=1, next_x=20, line_height=18):
    boxes = []
    x, y = 20, 20
    for index, char in enumerate(text):
        if char == '\n':
            x, y = next_x, y + line_height
        else:
            if not char.isspace():
                boxes.append(D.WordBox(index,index+1,x,y,x+8,y+12))
            x += 8
    result = D.Block(text, page=page, word_boxes=boxes)
    result.ocr_geometry = 'character'
    return result


def scan(blocks, file_type='pdf', **options):
    settings = R.configure_unified_settings(D.Settings(**options))
    doc = D.Document('sample.'+file_type,file_type,blocks)
    return [c for c in D.DetectorEngine(settings).scan_document(doc)
            if c.type_id=='CASE_NUMBER']


class WrappedCases(unittest.TestCase):
    def test_01_wrapped_and_normal_same_case_have_one_number(self):
        text = '不服（2024）苏0102\n民初728号民事判决。另见'+NUMBER+'。'
        found = scan([block(text)])
        self.assertEqual(len(found),1)
        self.assertEqual(found[0].count,2)
        self.assertEqual(re.sub(r'\s+','',found[0].value),NUMBER)
        self.assertEqual([text[o.start:o.end] for o in found[0].occurrences],
                         ['（2024）苏0102\n民初728号',NUMBER])

    def test_02_single_wrap_inside_each_case_component(self):
        for index in (3,6,9,12,14):
            text=NUMBER[:index]+'\n'+NUMBER[index:]
            with self.subTest(text=text):
                found=scan([block(text)])
                self.assertEqual(len(found),1)
                self.assertEqual(found[0].occurrences[0].text,text)
                self.assertEqual(re.sub(r'\s+','',found[0].value),NUMBER)

    def test_03_page_block_column_and_blank_line_boundaries(self):
        first,second='（2024）苏0102','民初728号'
        for blocks in ([block(first,1),block(second,2)],
                       [block(first,1),block(second,1)],
                       [block(first+'\n\n'+second)],
                       [block(first+D._PDF_CELL_BOUNDARY+'\n'+second)],
                       [block(first+'\n'+second,next_x=220)],
                       [block(first+'\n'+second,line_height=80)]):
            with self.subTest(text=[b.text for b in blocks]):
                self.assertEqual(scan(blocks),[])

    def test_04_not_a_general_document_or_numeric_concatenation(self):
        for text in ('（2024）合同\n编号728号','（2024）苏0102\n第728条','12345\n6789号'):
            self.assertEqual(scan([block(text)]),[])
        text='（2024）苏0102\n民初728号'
        for kind in ('txt','docx'):
            self.assertEqual(scan([block(text)],file_type=kind),[])

    def test_05_type_control_allowlist_and_missing_geometry(self):
        text='（2024）苏0102\n民初728号'
        self.assertEqual(scan([block(text)],disabled={'CASE_NUMBER'}),[])
        self.assertEqual(scan([block(text)],allowlist={NUMBER}),[])
        self.assertEqual(scan([D.Block(text,page=1)]),[])
        invalid=block(text)
        next(w for w in invalid.word_boxes if w.start>text.index('\n')).top=float('nan')
        self.assertEqual(scan([invalid]),[])

    def test_06_pdf_suggestions_keep_both_physical_segments(self):
        text='不服（2024）苏0102\n民初728号民事判决。另见'+NUMBER+'。'
        doc=D.Document('sample.pdf','pdf',[block(text)])
        found,_,unlocated=P._suggestions(doc,'contract',[],
            pages=[{'page':1,'width':600,'height':200}])
        cases=[c for c in found if c['type']=='CASE_NUMBER']
        self.assertEqual(len(cases),2)
        self.assertEqual(unlocated,[])
        self.assertEqual(len({c['placeholder'] for c in cases}),1)
        self.assertEqual({c['value'] for c in cases},{NUMBER})
        wrapped=next(c for c in cases if len(c['bboxes'])==2)
        self.assertEqual(wrapped['bboxes'],[[36,20,124,32],[20,38,68,50]])
        self.assertNotIn('不服',wrapped['value'])
        self.assertNotIn('民事判决',wrapped['value'])
        self.assertEqual(P._candidate_render_plan(wrapped,{'width':600,'height':200})['mode'],'replace')

    def test_07_single_line_stays_deduplicated_and_plain_engine_supported(self):
        self.assertEqual(scan([block(NUMBER)])[0].count,1)
        text='（2024）苏0102\n民初728号'
        found=D.DetectorEngine(D.Settings()).scan_document(D.Document('x.pdf','pdf',[block(text)]))
        self.assertEqual([(c.type_id,c.count) for c in found],[('CASE_NO',1)])


if __name__=='__main__':
    unittest.main()
