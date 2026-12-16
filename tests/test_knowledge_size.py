import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import knowledge_size as ks
from test_link_proposals import snapshot

FRONT = '---\ntitle: "x"\nsources:\n  - "[[links/a|A]]"\n---\n'
SOURCES = '## 원본 노트\n\n- [[links/a|A]]\n\n## 원본 출처 URL\n\n- https://example.com/a\n'


def note(body_chars, with_sources=True):
    body = '# 제목\n\n' + ('가' * body_chars)
    return FRONT + body + ('\n\n' + SOURCES if with_sources else '\n')


class TestMeasure(unittest.TestCase):
    def test_frontmatter_and_source_sections_are_not_counted(self):
        self.assertEqual(ks.measure(note(100)), ks.measure(note(100, with_sources=False)))

    def test_body_counts_its_own_characters(self):
        self.assertEqual(ks.measure(note(100)), len('# 제목\n\n') + 100)

    def test_ai_section_after_sources_is_kept(self):
        text = FRONT + '# t\n\n## 원본 출처 URL\n\n- https://x.example\n\n### 출처\n\n- [1] https://y.example\n\n## 다음\n\n본문'
        self.assertEqual(ks.body_text(text), '# t\n\n## 다음\n\n본문')

    def test_no_frontmatter_measures_whole_text(self):
        self.assertEqual(ks.measure('abc'), 3)


class TestBands(unittest.TestCase):
    def test_boundaries_are_inclusive_on_the_window(self):
        self.assertEqual(ks.band(799), 'under')
        self.assertEqual(ks.band(800), 'within')
        self.assertEqual(ks.band(2500), 'within')
        self.assertEqual(ks.band(2501), 'over')

    def test_custom_window(self):
        self.assertEqual(ks.band(50, 100, 200), 'under')
        self.assertEqual(ks.band(150, 100, 200), 'within')
        self.assertEqual(ks.band(250, 100, 200), 'over')

    def test_check_window_rejects_inverted_or_negative(self):
        with self.assertRaises(ValueError):
            ks.check_window(900, 800)
        with self.assertRaises(ValueError):
            ks.check_window(-1, 800)
        ks.check_window(800, 800)

    def test_guidance_states_the_window(self):
        text = ks.guidance(800, 2500)
        self.assertIn('800', text)
        self.assertIn('2500', text)


class TestScanAndCli(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = Path(self._tmp.name) / 'vault'
        self.merged = self.vault / 'LinkCollect' / 'curated' / 'merged'
        self.merged.mkdir(parents=True)
        (self.merged / 'small.md').write_text(note(100), encoding='utf-8')
        (self.merged / 'fit.md').write_text(note(1000), encoding='utf-8')
        (self.merged / 'big.md').write_text(note(3000), encoding='utf-8')

    def tearDown(self):
        self._tmp.cleanup()

    def test_scan_reports_each_note_band(self):
        rows = ks.scan(self.merged)
        self.assertEqual([(stem, band) for stem, _, band in rows],
                         [('big', 'over'), ('fit', 'within'), ('small', 'under')])
        self.assertEqual(ks.count_bands(rows), {'under': 1, 'within': 1, 'over': 1})

    def test_scan_of_missing_dir_is_empty(self):
        self.assertEqual(ks.scan(self.vault / 'nope'), [])

    def test_cli_overrides_move_notes_between_bands(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(ks.main(['--vault', str(self.vault), '--target-min-chars', '100',
                                      '--target-max-chars', '500', '--list']), 0)
        text = out.getvalue()
        self.assertIn('window=100..500 chars · notes=3 · under=0 within=1 over=2', text)
        self.assertIn('  1006  over    fit', text)

    def test_cli_is_read_only(self):
        before = snapshot(self.vault)
        with redirect_stdout(io.StringIO()):
            ks.main(['--vault', str(self.vault)])
        self.assertEqual(snapshot(self.vault), before)

    def test_cli_refuses_inverted_window(self):
        with self.assertRaises(SystemExit):
            with redirect_stdout(io.StringIO()):
                ks.main(['--vault', str(self.vault), '--target-min-chars', '900', '--target-max-chars', '100'])


if __name__ == '__main__':
    unittest.main()
