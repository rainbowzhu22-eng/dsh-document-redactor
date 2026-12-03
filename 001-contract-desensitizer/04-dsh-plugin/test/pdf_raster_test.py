# -*- coding: utf-8 -*-
"""PDF 栅格化路径：1.6.0 把 reportlab 换成 Pillow（包内 Python 3.9 装不了 reportlab 5.x）。

不依赖 reportlab 生成样例：手写一个最小文本 PDF，避免用"装不上的库"测"绕开它的实现"。
"""
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'core/scripts'))

import contract_redactor as R  # noqa: E402
import contract_sensitive_detector as D  # noqa: E402


def write_text_pdf(path, lines):
    content = "BT /F1 11 Tf 70 760 Td 14 TL\n" + "".join(f"({l}) Tj T*\n" for l in lines) + "ET\n"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        "/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        f"<< /Length {len(content)} >>\nstream\n{content}endstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    Path(path).write_bytes(out)


class PdfRaster(unittest.TestCase):
    def test_redacted_pdf_has_no_text_layer_and_keeps_page_size(self):
        import pypdfium2 as pdfium
        temp = tempfile.mkdtemp(prefix='pdf-raster-')
        source = os.path.join(temp, 'contract.pdf')
        write_text_pdf(source, ['Contact mobile 13800138000', 'email li@example.com'])
        out = os.path.join(temp, 'out.pdf')
        result = R.redact_file(source=source, selection={'enabled_types': sorted(D.TYPE_META)},
                               out_path=out, restore_mode=True, write_log=True,
                               allow_no_replacements=True)
        self.assertGreaterEqual(result['applied'], 2)
        doc = pdfium.PdfDocument(out)
        self.assertEqual(len(doc), 1)
        page = doc[0]
        self.assertEqual(page.get_textpage().get_text_range().strip(), '', '文字层未清除')
        width, height = page.get_size()
        self.assertAlmostEqual(width, 595, delta=2)
        self.assertAlmostEqual(height, 842, delta=2)
        self.assertTrue(os.path.exists(out + '.mapping.json'))


if __name__ == '__main__':
    unittest.main()
