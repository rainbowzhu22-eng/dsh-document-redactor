"""PDF regressions for court-role OCR fragments and physical line wrapping."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'core/scripts'))
import contract_sensitive_detector as D
import contract_pdf_project as P


def line(text, x, y, confidence=1.0, geometry='unknown'):
    return {'text': text, 'confidence': confidence, 'geometry': geometry,
            'boxes': [[x + .035*i, y, x + .035*(i+1), y + .06]
                      for i in range(len(text))]}


def suggestions(blocks):
    return P._suggestions(D.Document('court.pdf', 'pdf', blocks), 'contract', [],
                          pages=[{'page': 1, 'width': 600, 'height': 400}])[0]


class PdfJudgmentLayouts(unittest.TestCase):
    def test_01_ocr_reading_order_and_spaced_role_rebuilt_by_row(self):
        lines = [line('审', .10, .05), line('判', .25, .05), line('员', .40, .05),
                 line('本件核对无异', .05, .50), line('书记员', .1, .75),
                 line('赵景安', .65, .05), line('孙若宁', .65, .75)]
        blocks = P._court_signature_ocr_blocks(lines, 1, 600, 400)
        found = [c for c in suggestions(blocks) if c['type'] == 'PERSON_NAME']
        self.assertEqual({c['value'] for c in found}, {'赵景安', '孙若宁'})
        self.assertEqual(len(found), 2)
        self.assertTrue(all(c['geometry'] != 'character' for c in found))
        self.assertEqual(next(c for c in found if c['value']=='赵景安')['bbox'],
                         [390, 20, 453, 44])

    def test_02_low_ocr_score_preserved_with_existing_box_processing(self):
        lines = [line('书记员', .10, .75, .3), line('孙若宁', .65, .75, .3)]
        self.assertEqual(P._ocr_blocks(lines, 1, 600, 400), [])
        blocks = P._court_signature_ocr_blocks(lines, 1, 600, 400)
        found = [c for c in suggestions(blocks) if c['type'] == 'PERSON_NAME']
        self.assertEqual(len(found), 1)
        item = found[0]
        self.assertAlmostEqual(item['ocr_confidence'], .3)
        self.assertFalse(item['replaceable'])
        page = {'page':1,'width':600,'height':400,'reviewed':False,'stage':'ready'}
        self.assertEqual(P._candidate_render_plan(item, page)['mode'], 'box-replace')
        project = {'pages':[page], 'candidates':found, 'regions':[], 'undo':[],
                   'type_defaults':{'PERSON_NAME':True}, 'type_choices':{}}
        P._auto_disposition(project)
        self.assertTrue(P._effective_candidate_state(project,item)['selected'])
        self.assertEqual(item['auto_applied'], 'ocr_low')
        self.assertIn('low_ocr_confidence',item['review_reasons'])

    def test_03_different_rows_unrelated_words_and_invalid_boxes_rejected(self):
        self.assertEqual(P._court_signature_ocr_blocks(
            [line('审判员',.1,.05),line('赵景安',.65,.75)],1,600,400),[])
        self.assertEqual(P._court_signature_ocr_blocks(
            [line('项目',.1,.05),line('程序',.65,.05,.3)],1,600,400),[])
        bad=line('赵景安',.65,.05);bad['boxes'][0]=None
        self.assertEqual(P._court_signature_ocr_blocks(
            [line('审判员',.1,.05),bad],1,600,400),[])

    def test_04_exact_character_geometry_is_kept_not_invented(self):
        blocks=P._court_signature_ocr_blocks(
            [line('审判员',.1,.05,geometry='character'),
             line('赵景安',.65,.05,geometry='character')],1,600,400)
        found=[c for c in suggestions(blocks) if c['type']=='PERSON_NAME']
        self.assertTrue(found[0]['replaceable'])
        self.assertEqual(found[0]['geometry'],'character')

    def test_05_wrapped_known_party_role_propagates_original_name_span(self):
        text='上诉人：赵景安，男。\n本案中，上诉\n人赵景安在一审期间提出抗辩。'
        doc=D.Document('wrapped.pdf','pdf',[D.Block(text,page=1)])
        found=[c for c in D.DetectorEngine(D.Settings()).scan_document(doc) if c.type_id=='PERSON_NAME']
        self.assertEqual(len(found),1)
        self.assertEqual(len(found[0].occurrences),2)
        self.assertTrue(all(text[o.start:o.end]=='赵景安' for o in found[0].occurrences))

    def test_06_wrapped_narrative_word_is_not_a_person(self):
        for text in ['被上诉人曾长\n期在法院工作。','原告长\n期向被告催款。']:
            doc=D.Document('wrapped.pdf','pdf',[D.Block(text,page=1)])
            found=[c for c in D.DetectorEngine(D.Settings(retain_low_confidence=True)).scan_document(doc) if c.type_id=='PERSON_NAME']
            self.assertEqual(found,[])


if __name__=='__main__':
    unittest.main()
