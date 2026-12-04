"""Windows OCR whitespace geometry must not fail image candidate detection."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT/'release-prep/candidate-1.5.0/core'
if not CORE.is_dir():
    CORE = ROOT/'package/core' if (ROOT/'package/core').is_dir() else ROOT/'core'
sys.path.insert(0, str(CORE/'scripts'))
import contract_pixel_extra as E
import contract_pixel_regions as Pixels
from PIL import Image


class WindowsOcrGeometry(unittest.TestCase):
    def test_space_boxes_do_not_fail_the_formal_image_detector(self):
        line = dict(text='A B', boxes=[[.1,.1,.2,.3],None,[.5,.1,.6,.3]])
        self.assertEqual(E.line_bbox(line,100,100),[10,10,60,30])
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'synthetic.png';Image.new('RGB',(100,100),'white').save(path)
            self.assertIsInstance(Pixels.detect(path,[line],1,100,100),list)

    def test_span_offsets_are_preserved_across_spaces(self):
        line=dict(text='A B',boxes=[[.1,.1,.2,.3],None,[.5,.1,.6,.3]])
        self.assertEqual(E.char_span_bbox(line,2,3,100,100),[50,10,60,30])
        self.assertEqual(E.char_span_bbox(line,0,2,100,100),[10,10,20,30])
        self.assertIsNone(E.char_span_bbox(line,1,2,100,100))

    def test_missing_nonspace_geometry_is_not_invented(self):
        line=dict(text='AB',boxes=[[.1,.1,.2,.3],None])
        self.assertIsNone(E.char_span_bbox(line,0,2,100,100))
        self.assertIsNone(E.line_bbox(dict(text='A',boxes=[None]),100,100))
        self.assertIsNone(E.line_bbox(dict(text='A',boxes=[[0,0,float('nan'),1]]),100,100))


if __name__=='__main__':
    unittest.main()
