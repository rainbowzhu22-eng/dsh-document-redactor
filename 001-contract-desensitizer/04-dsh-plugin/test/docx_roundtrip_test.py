# -*- coding: utf-8 -*-
"""DOCX 端到端：脱敏 → 映射 → 还原逐字一致，并钉住表格姓名列识别。

交接清单 D7（按列头识别姓名列）此前只在 DS 侧有实现、插件侧未验证；
这里用一份包含"正文人名 + 紧贴电话 + 表单标签 + 日期区间 + 表格姓名列"的
虚构 DOCX 一次跑完整链路。
"""
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'core/scripts'))

from docx import Document  # noqa: E402
import contract_redactor as R  # noqa: E402
import contract_sensitive_detector as D  # noqa: E402

ALL_TYPES = sorted(D.TYPE_META.keys())


def build_docx(path):
    doc = Document()
    doc.add_paragraph('甲方：北京示例科技有限公司')
    doc.add_paragraph('联系人：黄志远手机：【13800001111】')
    doc.add_paragraph('制表人：赵敏  审核人：李强')
    doc.add_paragraph('任职期间 2020.03 — 2025.09')
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = '姓名'
    table.cell(0, 1).text = '部门'
    table.cell(1, 0).text = '孙浩然'
    table.cell(1, 1).text = '研发'
    doc.save(path)


class DocxRoundTrip(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.mkdtemp(prefix='docx-roundtrip-')
        self.source = os.path.join(self.temp, 'contract.docx')
        self.out = os.path.join(self.temp, 'contract_脱敏.docx')
        build_docx(self.source)
        self.result = R.redact_file(
            source=self.source, selection={'enabled_types': ALL_TYPES},
            out_path=self.out, restore_mode=True, write_log=True,
            allow_no_replacements=True)

    def test_restore_is_character_identical(self):
        restored = os.path.join(self.temp, 'restored.docx')
        R.restore_file(source=self.out, out_path=restored,
                       mapping_path=self.out + '.mapping.json')
        original_text = [p.text for p in Document(self.source).paragraphs if p.text.strip()]
        restored_text = [p.text for p in Document(restored).paragraphs if p.text.strip()]
        self.assertEqual(restored_text, original_text)

    def test_table_name_column_is_detected(self):
        """D7：表格姓名列没有标签，只能靠列头定位。"""
        redacted = Document(self.out)
        cells = [row.cells[0].text for row in redacted.tables[0].rows]
        self.assertEqual(cells[0], '姓名', '列头不应被替换')
        self.assertNotEqual(cells[1], '孙浩然', '表格姓名列未脱敏')
        self.assertIn('[自然人姓名', cells[1])

    def test_date_range_preserved_in_docx(self):
        texts = [p.text for p in Document(self.out).paragraphs]
        self.assertTrue(any('2020.03 — 2025.09' in t for t in texts), texts)

    def test_mapping_is_readable_json(self):
        import json
        with open(self.out + '.mapping.json', encoding='utf-8') as f:
            payload = json.load(f)
        self.assertEqual(payload['schema'], 'contract-mapping/v2')
        self.assertGreaterEqual(len(payload['entities']), 5)


if __name__ == '__main__':
    unittest.main()
