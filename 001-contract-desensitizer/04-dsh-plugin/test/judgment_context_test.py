"""REDACT-ITER-036/037: litigation names and exact court spans, without case-specific names."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'core/scripts'))
import contract_sensitive_detector as D
import contract_review_ext as E


def scan(text, **options):
    settings = E.configure_unified_settings(D.Settings(**options))
    return D.DetectorEngine(settings).scan_document(
        D.Document('judgment-context.txt', 'txt', [D.Block(text)]))


def names(text, **options):
    return [c for c in scan(text, **options) if c.type_id == 'PERSON_NAME']


class JudgmentContexts(unittest.TestCase):
    def test_01_party_headers_and_narrative_repetition(self):
        text = ('上诉人（原审被告）：赵景安，男。\n被上诉人（原审原告）：孙若宁，女。\n'
                '上诉人赵景安因与被上诉人孙若宁发生纠纷。原告孙若宁向被告赵景安催款。')
        found = names(text)
        self.assertEqual({c.value for c in found}, {'赵景安', '孙若宁'})
        self.assertEqual({c.value: len(c.occurrences) for c in found}, {'赵景安': 3, '孙若宁': 3})
        self.assertTrue(all(c.confidence >= .7 for c in found))
        for candidate in found:
            for occurrence in candidate.occurrences:
                self.assertEqual(text[occurrence.start:occurrence.end], candidate.value)

    def test_02_judicial_names_in_prose_and_unlabelled_reference(self):
        text = ('庭审由书记员陈若宁代为记录，但陈若宁并未回避。\n'
                '一审时审判员赵景安全程在场，审判员赵景安向双方告知权利。\n'
                '陈若宁和她没有其他关系。')
        self.assertEqual({c.value: len(c.occurrences) for c in names(text)},
                         {'陈若宁': 3, '赵景安': 2})

    def test_03_acting_judge_spacing_and_compound_surnames(self):
        for text, expected in [('代理审判员赵景安', '赵景安'),
                               ('代 理 审 判 员\u3000欧 阳 若 宁', '欧阳若宁'),
                               ('原告：司马若宁，女。', '司马若宁'),
                               ('被告李强认为证据不足。', '李强'),
                               ('第三人王若安，男。', '王若安')]:
            with self.subTest(text=text):
                self.assertEqual([D._norm_key(c.value) for c in names(text)], [expected])

    def test_04_procedural_words_and_organizations_are_not_people(self):
        for text in ('原告请求驳回上诉。', '被告陈述事实。', '原告程序合法。',
                     '书记员负责记录。', '代理审判员负责本案。',
                     '一审书记员是否应当回避。', '被上诉人有利害关系。',
                     '被上诉人从未向上诉人催告还款。', '原告一直向被告主张权利。',
                     '被告尚未向原告提交证据。',
                     '被告公司依法成立。', '原告：王氏有限公司。',
                     '审判员\n程序正常。', '原告\n赵景安，男。'):
            with self.subTest(text=text):
                self.assertEqual(names(text, retain_low_confidence=True), [])
        # Existing weak generic candidates do not gain litigation propagation evidence.
        self.assertLess(names('当事人陈述等证据。', retain_low_confidence=True)[0].confidence, .7)
        found = names('联系人：程序\n但程序并未完成。')
        self.assertEqual(len(found[0].occurrences), 1)

    def test_05_controls_allowlist_and_propagation_switch(self):
        text = '书记员赵景安代为记录，但赵景安并未回避。'
        self.assertEqual(names(text, disabled={'PERSON_NAME'}), [])
        self.assertEqual(names(text, allowlist={'赵景安'}), [])
        self.assertEqual(len(names(text, propagate_names=False)[0].occurrences), 1)
        self.assertEqual(len(names(text)[0].occurrences), 2)

    def test_06_court_appeal_prefix_excluded_with_exact_offsets(self):
        for name in ('陕西省甘泉县人民法院', '北京市第一中级人民法院',
                     '上海市知识产权法院', '最高人民法院'):
            for prefix in ('不服', '原告不服', '因不服', '上诉人不服', '在', '期在', '曾长\n期在'):
                text = prefix + name + '的判决，提起上诉。'
                courts = [c for c in scan(text) if c.type_id == 'COURT_NAME']
                with self.subTest(text=text):
                    self.assertEqual([c.value for c in courts], [name])
                    occurrence = courts[0].occurrences[0]
                    self.assertEqual((occurrence.start, occurrence.end),
                                     (len(prefix), len(prefix) + len(name)))

    def test_07_court_baseline_contexts_and_litigation_profile(self):
        name = '北京市第一中级人民法院'
        for text in (name, '向' + name + '起诉。', '由' + name + '审理。',
                     '所在地' + name, '法院：' + name):
            self.assertEqual([c.value for c in scan(text) if c.type_id == 'COURT_NAME'], [name])
        settings = D.Settings(extra_specs=E.litigation_specs(),
                              extra_type_meta=E.litigation_type_meta())
        text = '不服' + name + '的判决。'
        found = D.DetectorEngine(settings).scan_document(
            D.Document('litigation.txt', 'txt', [D.Block(text)]))
        self.assertEqual([c.value for c in found if c.type_id == 'COURT_NAME'], [name])
        for name in ('向阳区人民法院', '由旺县人民法院', '为民县人民法院'):
            self.assertEqual([c.value for c in scan(name) if c.type_id == 'COURT_NAME'], [name])


if __name__ == '__main__':
    unittest.main()
