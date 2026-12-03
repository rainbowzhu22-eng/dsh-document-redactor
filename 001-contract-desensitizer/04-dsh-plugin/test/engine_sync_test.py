# -*- coding: utf-8 -*-
"""1.6.0 引擎同步的回归：与 DS 逐字节一致 + 七类已修缺陷。

每个用例对应交接清单里的一个实测缺陷（2026-12-03 勘察报告 §2）。
判定方式统一走 `redact_file()` 的真实链路，不直接调检测器内部函数——
避免"检测器改了、改写链路没跟上"这类假绿。
"""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'core/scripts'))

import contract_redactor as R  # noqa: E402
import contract_sensitive_detector as D  # noqa: E402
import _vault as VAULT  # noqa: E402

ALL_TYPES = sorted(D.TYPE_META.keys())

# DS 侧唯一真源；不存在时相关用例跳过（CI/他人机器未必有该仓库）。
DEFAULT_VENDOR = Path.home() / 'WorkBuddy/2026-11-27-18-22-40/desens-studio/engine/vendor'


def vendor_dir():
    env = os.environ.get('DS_ENGINE_VENDOR')
    if env:
        return Path(env)
    return DEFAULT_VENDOR


def redact_text(text, custom_terms=None):
    """跑一遍真实链路，返回（脱敏后文本，mapping items）。"""
    temp = tempfile.mkdtemp(prefix='engine-sync-')
    source = os.path.join(temp, 'input.txt')
    Path(source).write_text(text, encoding='utf-8')
    out = os.path.join(temp, 'out.txt')
    R.redact_file(source=source, selection={'enabled_types': ALL_TYPES}, out_path=out,
                  restore_mode=True, write_log=True, allow_no_replacements=True,
                  custom_terms=custom_terms)
    produced = Path(out).read_text(encoding='utf-8') if os.path.exists(out) else ''
    mapping = Path(out + '.mapping.json')
    items = json.loads(mapping.read_text(encoding='utf-8')).get('items', []) \
        if mapping.exists() else []
    return produced, items


def person_values(items):
    return [it.get('original') for it in items if it.get('type') == 'PERSON_NAME']


class EngineParity(unittest.TestCase):
    def test_engine_files_are_byte_identical_to_desens_studio(self):
        vendor = vendor_dir()
        if not (vendor / 'contract_redactor.py').exists():
            self.skipTest(f'未找到 DS 引擎：{vendor}')
        for name in ('contract_redactor.py', 'contract_sensitive_detector.py'):
            ours = hashlib.sha256((ROOT / 'core/scripts' / name).read_bytes()).hexdigest()
            theirs = hashlib.sha256((vendor / name).read_bytes()).hexdigest()
            self.assertEqual(ours, theirs, f'{name} 与 DS 端不一致，请用 cp 同步而不是手改')

    def test_plugin_vault_is_plaintext_on_purpose(self):
        """加密未启用是明确决策（见 _vault.py 文档），不能悄悄变成已加密。"""
        self.assertFalse(VAULT.available())
        self.assertEqual(VAULT._MAGIC, b'')
        payload = {'schema': 'contract-mapping/v1', 'items': [{'value': '张三'}]}
        temp = tempfile.mkdtemp(prefix='vault-')
        path = os.path.join(temp, 'x.mapping.json')
        VAULT.dump(payload, path)
        raw = Path(path).read_bytes()
        self.assertFalse(raw.startswith(b'DSV1'))
        self.assertEqual(json.loads(raw.decode('utf-8')), payload)


class NameDetectionFixes(unittest.TestCase):
    def test_numbered_list_name_before_contact_field(self):
        """交接 §2.1：编号列表后的人名，此前整列漏检。"""
        out, items = redact_text('1. 孙浩然  手机 13800138000\n')
        self.assertIn('孙浩然', person_values(items))
        self.assertNotIn('孙浩然', out)

    def test_form_label_name_needs_colon(self):
        """交接 §2.2：制表人/审核人这类表单字段此前完全不在标签表里。"""
        _, items = redact_text('制表人：赵敏，联系电话：13900001111\n')
        self.assertIn('赵敏', person_values(items))

    def test_form_label_without_colon_is_not_a_name(self):
        """反向保护：正文里的「审核人认为…」不能被当人名。"""
        _, items = redact_text('审核人认为该条款需要修改，填表人需注意格式。\n')
        self.assertEqual(person_values(items), [])

    def test_surname_missing_from_table_granted_by_strong_label(self):
        """交接 §2.3：姓氏表缺「原」，强标签 + 冒号时应放行。"""
        _, items = redact_text('姓名：原高伟\n')
        self.assertIn('原高伟', person_values(items))

    def test_name_tight_against_field_label(self):
        """交接 §2.4：PDF 抽出的「黄志远手机」不带空格，此前人名漏检。"""
        _, items = redact_text('联系人：黄志远手机：【13800001111】\n')
        self.assertIn('黄志远', person_values(items))

    def test_bare_line_name_with_contact_cue(self):
        """交接 §2.5：整行只有一个姓名时，靠相邻行联系方式佐证。"""
        _, items = redact_text('孙浩然\n联系电话：13900001111\n')
        self.assertIn('孙浩然', person_values(items))

    def test_short_sentence_line_is_not_a_name(self):
        """反向保护：正文短句不能被「整行姓名」规则吃成人名。"""
        _, items = redact_text('同意。\n联系电话：13900001111\n')
        self.assertEqual(person_values(items), [])


class OrgAndDateFixes(unittest.TestCase):
    def test_date_range_is_not_mangled(self):
        """交接 §2.6：旧正则把「2020.03 — 2025.09」吃成「[日期#1]25.09」。"""
        text = '任职期间 2020.03 — 2025.09\n'
        out, _ = redact_text(text)
        self.assertIsNone(re.search(r'\[日期#\d+\]\d', out), f'日期被截断：{out!r}')

    def test_narrative_fragment_is_not_an_org(self):
        """交接 §2.7：含「的」的长叙述片段不应因尾部「商会」被当机构名。"""
        text = '民间性有机统一基本特征的人民团体和商会应当依法登记。\n'
        out, items = redact_text(text)
        orgs = [it.get('original') for it in items if it.get('type') == 'ORG_NAME']
        self.assertFalse([v for v in orgs if '人民团体' in (v or '')], orgs)
        self.assertIn('人民团体和商会', out)


class GuardRails(unittest.TestCase):
    def test_custom_terms_still_reach_the_engine(self):
        """1.5.x 已有能力，钉住防止重构退回（DS 端曾出现词表被静默丢弃）。"""
        out, items = redact_text('1. 孙浩然  手机 13800138000  邮箱 sun@example.com\n',
                                 custom_terms=[{'label': '自然人姓名', 'values': ['孙浩然']}])
        self.assertNotIn('孙浩然', out)
        self.assertIn('[手机号码#1]', out)  # 词表只扩姓名，不改变手机号的类型判定

    def test_mapping_and_log_are_readable_json(self):
        """插件版落盘必须仍是可读 JSON（下载映射/历史列表依赖它）。"""
        _, _ = redact_text('联系人：黄志远手机：【13800001111】\n')
        temp = tempfile.mkdtemp(prefix='mapping-')
        source = os.path.join(temp, 'a.txt')
        Path(source).write_text('手机 13800138000\n', encoding='utf-8')
        out = os.path.join(temp, 'a.out.txt')
        R.redact_file(source=source, selection={'enabled_types': ALL_TYPES}, out_path=out,
                      restore_mode=True, write_log=True, allow_no_replacements=True)
        for path in (out + '.mapping.json', out + '.redaction.log'):
            with open(path, 'r', encoding='utf-8') as f:
                json.load(f)


if __name__ == '__main__':
    unittest.main()
