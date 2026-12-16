import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import knowledge_size as ks
import link_proposals as lp
import merge_drafts as md
import split_drafts as sd
from test_link_clusters import build_topic_vault
from test_link_proposals import snapshot

BIG = 'big-note'
URLS = ['https://e.com/p0', 'https://e.com/p1']


def merged_note(body_chars, title='큰 노트', urls=URLS):
    paragraphs = []
    for i in range(body_chars // 200 + 1):
        paragraphs.append('## 주제 {}\n\n'.format(i) + '가나다라마바사 ' * 20)
    body = '\n\n'.join(paragraphs)[:body_chars]
    lines = ['---', 'title: "{}"'.format(title), 'sources:', '  - "[[links/p0|파스타 맛집 0 추천]]"',
             '  - "[[links/p1|파스타 맛집 1 추천]]"', 'ai_augmented: true', 'status: "approved"', '---', '',
             '# ' + title, '', '## 원본 노트', '', '- [[links/p0|파스타 맛집 0 추천]]', '- [[links/p1|파스타 맛집 1 추천]]',
             '', '## 원본 출처 URL', '']
    lines += ['- ' + u for u in urls] + ['', body, '']
    return '\n'.join(lines)


def part_body(chars):
    return '나다라 ' * (chars // 4)


def default_reply(urls):
    """Two well-formed parts; every source URL is kept in part 1."""
    return '=== PART 1 ===\n{}\n출처: {}\n=== PART 2 ===\n{}\n'.format(part_body(1200), ' '.join(urls), part_body(1200))


class SplitApi:
    """Stands in for pipeline.api_json; never touches the network. Reads the URLs it must keep from the prompt."""

    def __init__(self, reply=default_reply, fail_times=0, cost=0.002):
        self.reply = reply
        self.fail_times = fail_times
        self.cost = cost
        self.calls = 0
        self.payloads = []

    def __call__(self, config, endpoint, payload, timeout=90):
        self.calls += 1
        self.payloads.append(payload)
        if self.calls <= self.fail_times:
            raise RuntimeError('simulated provider failure')
        tail = payload['messages'][1]['content'].split('반드시 포함할 출처 URL:')[1]
        urls = re.findall(r'https?://\S+', tail)
        return {'choices': [{'message': {'content': self.reply(urls)}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 3000, 'completion_tokens': 1000, 'cost': self.cost}}


class SplitBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = build_topic_vault(Path(self._tmp.name), with_investment=False)
        self.base = self.vault / 'LinkCollect'
        self.merged = self.base / 'curated' / 'merged'
        self.merged.mkdir(parents=True)
        self.write_merged(BIG, merged_note(3000))
        self.write_merged('fit-note', merged_note(1500, title='적당한 노트'))
        self.write_merged('small-note', merged_note(400, title='작은 노트'))

    def tearDown(self):
        self._tmp.cleanup()

    def write_merged(self, stem, text):
        (self.merged / (stem + '.md')).write_text(text, encoding='utf-8')

    def split_dir(self, stem=BIG):
        return self.base / 'curated' / '_inbox' / 'split_drafts' / stem

    def run_split(self, api, max_cost=0.2, max_drafts=3, daily_max_drafts=10, window=(800, 2500)):
        return sd.run_split(str(self.vault), True, max_drafts, max_cost, api_json_fn=api, config={},
                            created='2026-12-16T00:00:00', daily_max_cost=1.0,
                            daily_max_drafts=daily_max_drafts, today='2026-12-16', window=window)

    def approve_all_parts(self, stem=BIG):
        for path in sorted(self.split_dir(stem).glob('part-*.md')):
            text = path.read_text(encoding='utf-8')
            path.write_text(text.replace('status: "pending_review"', 'status: "approved"', 1), encoding='utf-8')


class TestPlanning(SplitBase):
    def test_dry_run_lists_only_oversize_notes_and_makes_no_calls(self):
        before = snapshot(self.vault)
        api = SplitApi()
        with mock.patch.object(md, '_live_provider', side_effect=AssertionError('provider loaded')):
            counts, lines = sd.run_split(str(self.vault), False, 3, 0.2)
        self.assertEqual(api.calls, 0)
        self.assertEqual(counts['planned'], 1)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith('[dry-run] would split {} ('.format(BIG)))
        self.assertEqual(snapshot(self.vault), before)

    def test_main_defaults_to_dry_run(self):
        out = io.StringIO()
        with mock.patch.object(md, '_live_provider', side_effect=AssertionError('provider loaded')), \
                redirect_stdout(out):
            self.assertEqual(sd.main(['--vault', str(self.vault)]), 0)
        self.assertIn('[dry-run] planned=1 no AI calls made', out.getvalue())

    def test_widening_the_window_plans_nothing(self):
        counts, _ = sd.run_split(str(self.vault), False, 3, 0.2, window=(800, 5000))
        self.assertEqual(counts['planned'], 0)

    def test_existing_split_folder_is_not_planned_again(self):
        self.run_split(SplitApi())
        counts, _ = sd.run_split(str(self.vault), False, 3, 0.2)
        self.assertEqual(counts['planned'], 0)

    def test_parent_longer_than_input_limit_is_skipped_without_a_call(self):
        api = SplitApi()
        with mock.patch.object(sd, 'SPLIT_INPUT_MAX_CHARS', 100):
            counts, lines = self.run_split(api)
        self.assertEqual(api.calls, 0)
        self.assertEqual(counts['skipped'], 1)
        self.assertFalse(self.split_dir().exists())

    def test_invalid_note_name_is_refused(self):
        with self.assertRaises(ValueError):
            sd.run_accept(str(self.vault), '../x')


class TestLiveSplit(SplitBase):
    def test_parts_are_standalone_with_sibling_parent_and_source_links(self):
        api = SplitApi()
        counts, _ = self.run_split(api)
        self.assertEqual((counts['drafted'], counts['calls']), (1, 1))
        parts = sorted(self.split_dir().glob('part-*.md'))
        self.assertEqual([p.name for p in parts], ['part-1.md', 'part-2.md'])
        first = parts[0].read_text(encoding='utf-8')
        fm = lp.parse_frontmatter(first)
        self.assertEqual((fm['status'], fm['ai_augmented'], fm['parent'], fm['part'], fm['of']),
                         ('pending_review', True, BIG, 1, 2))
        self.assertIn('[[' + BIG + '-part-2|', first)
        self.assertIn('[[' + BIG + '|', first)
        self.assertIn('[[links/p0|', first)
        for part in parts:
            text = part.read_text(encoding='utf-8')
            for url in URLS:
                self.assertIn(url, text)
            self.assertIn(sd.PART_AI_BEGIN.format(int(part.stem[-1])), text)

    def test_every_part_is_within_the_size_window(self):
        self.run_split(SplitApi())
        for part in sorted(self.split_dir().glob('part-*.md')):
            size = ks.measure(part.read_text(encoding='utf-8'))
            self.assertEqual(ks.band(size), 'within', part.name)

    def test_request_asks_for_window_and_lists_every_source_url(self):
        api = SplitApi()
        self.run_split(api)
        system = api.payloads[0]['messages'][0]['content']
        self.assertIn('800', system)
        self.assertIn('2500', system)
        for url in URLS:
            self.assertIn(url, api.payloads[0]['messages'][1]['content'])

    def test_reply_that_drops_a_source_url_is_rejected_and_nothing_is_written(self):
        api = SplitApi(reply=lambda urls: '=== PART 1 ===\n{}\n=== PART 2 ===\n{}'.format(part_body(1200), part_body(1200)))
        counts, lines = self.run_split(api)
        self.assertEqual(api.calls, md.MAX_ATTEMPTS)
        self.assertEqual((counts['drafted'], counts['failed'], counts['rejected']), (0, 1, 2))
        self.assertTrue(any('dropped_source' in line for line in lines))
        self.assertFalse(self.split_dir().exists())

    def test_malformed_replies_are_rejected(self):
        cases = {
            'part_count': lambda urls: 'no markers at all ' + ' '.join(urls),
            'part_numbering': lambda urls: '=== PART 2 ===\nx\n=== PART 3 ===\ny ' + ' '.join(urls),
            'empty_part': lambda urls: '=== PART 1 ===\n\n=== PART 2 ===\nz ' + ' '.join(urls),
        }
        for reason, reply in cases.items():
            counts, lines = self.run_split(SplitApi(reply=reply))
            self.assertEqual(counts['drafted'], 0, reason)
            self.assertTrue(any(reason in line for line in lines), reason)
        self.assertFalse(self.split_dir().exists())

    def test_failed_call_writes_nothing_and_retries_once(self):
        api = SplitApi(fail_times=99)
        counts, _ = self.run_split(api)
        self.assertEqual((api.calls, counts['failed'], counts['drafted']), (md.MAX_ATTEMPTS, 1, 0))
        self.assertFalse(self.split_dir().exists())

    def test_one_failure_then_success_within_retry(self):
        api = SplitApi(fail_times=1)
        counts, _ = self.run_split(api)
        self.assertEqual((api.calls, counts['drafted']), (2, 1))

    def test_zero_cost_cap_makes_no_call(self):
        api = SplitApi()
        counts, _ = self.run_split(api, max_cost=0)
        self.assertEqual((api.calls, counts['stop']), (0, 'max_cost'))

    def test_split_and_merge_share_the_daily_draft_counter(self):
        self.write_merged('another-big', merged_note(3000, title='또 다른 큰 노트'))
        api = SplitApi()
        counts, _ = self.run_split(api, daily_max_drafts=1)
        self.assertEqual((counts['drafted'], api.calls, counts['stop']), (1, 1, 'daily_drafts'))
        ledger = json.loads((self.vault / '.linkcollect' / 'merge_spend.json').read_text(encoding='utf-8'))
        self.assertEqual(ledger['days']['2026-12-16']['drafts'], 1)
        self.assertGreater(ledger['days']['2026-12-16']['cost_usd'], 0)

    def test_writes_stay_inside_split_drafts_and_ledger(self):
        before = snapshot(self.vault)
        self.run_split(SplitApi())
        after = snapshot(self.vault)
        added = set(after) - set(before)
        self.assertEqual(added, {'LinkCollect/curated/_inbox/split_drafts/{}/part-{}.md'.format(BIG, n)
                                 for n in (1, 2)} | {'.linkcollect/merge_spend.json', '.linkcollect/.merge_spend.lock'})
        self.assertEqual({k for k in before if before[k] != after.get(k)}, set())

    def test_main_live_uses_the_provider_seam(self):
        out = io.StringIO()
        with mock.patch.object(md, '_live_provider', return_value=(SplitApi(), {})), redirect_stdout(out):
            self.assertEqual(sd.main(['--vault', str(self.vault), '--live']), 0)
        self.assertIn('live planned=1 drafted=1', out.getvalue())

    def test_live_and_accept_together_are_refused(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            sd.main(['--vault', str(self.vault), '--live', '--accept', BIG])


class TestNames(unittest.TestCase):
    def test_slug_names_with_plus_and_hangul_are_accepted(self):
        sd.check_stem('파스타-맛집-0-추천-+-파스타-맛집-1-추천')

    def test_path_like_or_hidden_names_are_refused(self):
        for bad in ('', '.hidden', '../x', 'a/b', 'a\b', 'x' * 200):
            with self.assertRaises(ValueError, msg=bad):
                sd.check_stem(bad)


class TestParsing(unittest.TestCase):
    def test_well_formed_reply_splits_into_ordered_parts(self):
        parts, reason = sd.parse_parts('=== PART 1 ===\na\n=== PART 2 ===\nb https://e.com/x', ['https://e.com/x'])
        self.assertEqual((parts, reason), (['a', 'b https://e.com/x'], ''))

    def test_dropped_url_is_reported(self):
        parts, reason = sd.parse_parts('=== PART 1 ===\na\n=== PART 2 ===\nb', ['https://e.com/x'])
        self.assertIsNone(parts)
        self.assertEqual(reason, 'dropped_source')


class TestAccept(SplitBase):
    def setUp(self):
        super().setUp()
        self.run_split(SplitApi())
        self.original = (self.merged / (BIG + '.md')).read_text(encoding='utf-8')

    def test_partially_approved_split_is_refused_and_nothing_moves(self):
        path = self.split_dir() / 'part-1.md'
        path.write_text(path.read_text(encoding='utf-8').replace('pending_review', 'approved', 1), encoding='utf-8')
        with self.assertRaises(ValueError):
            sd.run_accept(str(self.vault), BIG)
        self.assertTrue((self.merged / (BIG + '.md')).is_file())
        self.assertFalse((self.merged / (sd.part_stem(BIG, 1) + '.md')).exists())

    def test_accept_places_parts_archives_parent_and_marks_parts_applied(self):
        self.approve_all_parts()
        written = sd.run_accept(str(self.vault), BIG)
        self.assertIn('curated/merged/' + sd.part_stem(BIG, 1) + '.md', written)
        self.assertFalse((self.merged / (BIG + '.md')).exists())
        archived = self.base / 'curated' / '_archive' / (BIG + '.md')
        self.assertEqual(archived.read_text(encoding='utf-8'), self.original)
        for n in (1, 2):
            self.assertTrue((self.merged / (sd.part_stem(BIG, n) + '.md')).is_file())
        for path in self.split_dir().glob('part-*.md'):
            self.assertEqual(lp.parse_frontmatter(path.read_text(encoding='utf-8'))['status'], 'applied')
        self.assertTrue((self.merged / 'fit-note.md').is_file())
        self.assertTrue((self.merged / 'small-note.md').is_file())

    def test_accepted_parts_are_within_window_and_not_replanned(self):
        self.approve_all_parts()
        sd.run_accept(str(self.vault), BIG)
        rows = ks.scan(self.merged)
        self.assertEqual(ks.count_bands(rows)['over'], 0)
        counts, _ = sd.run_split(str(self.vault), False, 3, 0.2)
        self.assertEqual(counts['planned'], 0)

    def test_second_accept_is_refused(self):
        self.approve_all_parts()
        sd.run_accept(str(self.vault), BIG)
        with self.assertRaises(ValueError):
            sd.run_accept(str(self.vault), BIG)

    def test_accept_never_overwrites_an_existing_part_note(self):
        self.approve_all_parts()
        existing = self.merged / (sd.part_stem(BIG, 2) + '.md')
        existing.write_text('USER NOTE', encoding='utf-8')
        with self.assertRaises(FileExistsError):
            sd.run_accept(str(self.vault), BIG)
        self.assertEqual(existing.read_text(encoding='utf-8'), 'USER NOTE')
        self.assertFalse((self.merged / (sd.part_stem(BIG, 1) + '.md')).exists())
        self.assertTrue((self.merged / (BIG + '.md')).is_file())

    def test_accept_refuses_when_parent_is_missing(self):
        self.approve_all_parts()
        (self.merged / (BIG + '.md')).unlink()
        with self.assertRaises(ValueError):
            sd.run_accept(str(self.vault), BIG)

    def test_accept_cli_prints_targets(self):
        self.approve_all_parts()
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(sd.main(['--vault', str(self.vault), '--accept', BIG]), 0)
        self.assertIn('accepted -> curated/merged/' + sd.part_stem(BIG, 1) + '.md', out.getvalue())


if __name__ == '__main__':
    unittest.main()
