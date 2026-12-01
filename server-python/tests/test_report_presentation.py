import copy
import unittest

from app.report_presentation import attach_evidence_ranges, render_report


def evidence(claim='知识点一', text='真实原文', timestamp=62000):
    return {'claim': claim, 'content': text, 'source': 'ASR', 'timestampMs': timestamp}


def report(items):
    return {'title': '报告', 'conclusions': [i['claim'] for i in items],
            'evidence': items, 'sections': [], 'suggestions': []}


class ReportPresentationTests(unittest.TestCase):
    def setUp(self):
        self.segment = {'startMs': 60000, 'endMs': 93456,
                        'transcript': '真实原文，补充证据', 'ocrTexts': []}

    def test_real_bounds_not_fixed_minute(self):
        r = report([evidence()])
        attach_evidence_ranges(r, [self.segment])
        self.assertEqual(r['evidence'][0]['segmentEndMs'], 93456)
        self.assertEqual(r['evidence'][0]['timestampMs'], 62000)
        self.assertIn('[01:00–01:33](#video-t=60)', render_report(r))

    def test_invalid_quote_does_not_acquire_range(self):
        r = report([evidence(text='虚构原文')])
        r['evidence'][0]['segmentEndMs'] = 999999
        attach_evidence_ranges(r, [self.segment])
        self.assertNotIn('segmentEndMs', r['evidence'][0])
        self.assertIn('位置待核验', render_report(r))

    def test_old_report_no_invented_end(self):
        r = report([evidence()])
        self.assertIn('[01:02](#video-t=62)（位置待核验）', render_report(r))
        self.assertNotIn('01:33', render_report(r))

    def test_ambiguous_ranges_are_not_promoted(self):
        r = report([evidence()])
        attach_evidence_ranges(r, [self.segment, {**self.segment, 'endMs': 100000}])
        self.assertNotIn('segmentEndMs', r['evidence'][0])

    def test_shared_range_and_quote_grouping(self):
        r = report([evidence(), evidence('知识点二')])
        attach_evidence_ranges(r, [self.segment])
        text = render_report(r)
        main, appendix = text.split('## 原始视频证据')
        self.assertEqual(main.count('[01:00–01:33]'), 1)
        self.assertEqual(appendix.count('真实原文'), 1)
        self.assertIn('知识点一', main)
        self.assertIn('知识点二', main)

    def test_duplicate_sections_and_suggestions(self):
        r = report([evidence()])
        r['sections'] = [{'title': '学习要点', 'items': ['知识点一。', '新要点']}]
        r['suggestions'] = ['新要点。']
        before = copy.deepcopy(r)
        text = render_report(r)
        self.assertEqual(text.count('知识点一'), 1)
        self.assertEqual(text.count('新要点'), 1)
        self.assertNotIn('## 建议', text)
        self.assertEqual(r, before)

    def test_multiple_ranges_preserved(self):
        r = report([evidence(), evidence(timestamp=100000, text='其他原文')])
        attach_evidence_ranges(r, [self.segment, {'startMs': 95000, 'endMs': 120000,
                                                  'transcript': '其他原文', 'ocrTexts': []}])
        main = render_report(r).split('## 原始视频证据')[0]
        self.assertIn('01:00–01:33', main)
        self.assertIn('01:35–02:00', main)

    def test_negative_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            render_report(report([evidence(timestamp=-1)]))

    def test_quote_markup_is_not_a_heading(self):
        r = report([evidence(text='原文\n## 标题')])
        self.assertIn('> \\#\\# 标题', render_report(r))


if __name__ == '__main__':
    unittest.main()
