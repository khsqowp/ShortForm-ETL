import io
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import ai_notes
import link_proposals as lp
import merge_drafts as md
from test_link_proposals import build_vault, snapshot

PASTA_A = '서울 파스타 맛집 추천'
PASTA_B = '홍대 파스타 맛집'
ASYNC_A = 'asyncio 튜토리얼'
ASYNC_B = 'python asyncio 고급 패턴'


class FakeApi:
    """Stands in for pipeline.api_json; never touches the network."""

    def __init__(self, fail_times=0, finish_reason='stop', cost=0.001, body='AI 병합 본문'):
        self.fail_times = fail_times
        self.finish_reason = finish_reason
        self.cost = cost
        self.body = body
        self.calls = 0
        self.payloads = []

    def __call__(self, config, endpoint, payload, timeout=90):
        self.calls += 1
        self.payloads.append(payload)
        if self.calls <= self.fail_times:
            raise RuntimeError('simulated provider failure')
        return {'choices': [{'message': {'content': self.body}, 'finish_reason': self.finish_reason}],
                'usage': {'prompt_tokens': 1000, 'completion_tokens': 500, 'cost': self.cost}}


def proposal_path(vault, a_title, b_title):
    for path in sorted((vault / 'LinkCollect' / 'curated' / '_inbox' / 'proposals').glob('*.md')):
        fm = lp.parse_frontmatter(path.read_text(encoding='utf-8'))
        if {fm['a_title'], fm['b_title']} == {a_title, b_title}:
            return path, fm
    raise AssertionError('no proposal for {} / {}'.format(a_title, b_title))


def set_proposal_status(vault, a_title, b_title, status):
    path, _ = proposal_path(vault, a_title, b_title)
    text = path.read_text(encoding='utf-8')
    path.write_text(re.sub(r'^status: .*$', 'status: "{}"'.format(status), text, count=1, flags=re.M), encoding='utf-8')
    return lp.parse_frontmatter(path.read_text(encoding='utf-8'))['proposal_id']


def set_draft_status(draft, status):
    text = draft.read_text(encoding='utf-8')
    draft.write_text(re.sub(r'^status: .*$', 'status: "{}"'.format(status), text, count=1, flags=re.M), encoding='utf-8')


class MergeDraftsBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.vault = build_vault(self.root)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(lp.main(['--vault', str(self.vault)]), 0)
        self.pasta_id = set_proposal_status(self.vault, PASTA_A, PASTA_B, 'approved')
        self.base = self.vault / 'LinkCollect'
        self.drafts = self.base / 'curated' / '_inbox' / 'merge_drafts'

    def tearDown(self):
        self._tmp.cleanup()

    def draft_files(self):
        return sorted(p.name for p in self.drafts.glob('*.md')) if self.drafts.is_dir() else []

    def run_live(self, api, max_drafts=3, max_cost=0.05, daily_max_cost=1.0, daily_max_drafts=10, today='2026-12-16'):
        return md.run_generate(str(self.vault), True, max_drafts, max_cost, api_json_fn=api, config={},
                               created='2026-12-16T00:00:00', daily_max_cost=daily_max_cost,
                               daily_max_drafts=daily_max_drafts, today=today)


class TestDryRunAndSelection(MergeDraftsBase):
    def test_dry_run_makes_zero_calls_and_writes_nothing(self):
        before = snapshot(self.vault)
        with mock.patch.object(ai_notes, 'chat_completion', side_effect=AssertionError('called')) as call, \
                mock.patch.object(md, '_live_provider', side_effect=AssertionError('provider loaded')):
            counts, lines = md.run_generate(str(self.vault), False, 3, 0.05)
        self.assertEqual(call.call_count, 0)
        self.assertEqual(counts['planned'], 1)
        self.assertTrue(any(line.startswith('[dry-run] would draft ' + self.pasta_id) for line in lines))
        self.assertEqual(snapshot(self.vault), before)

    def test_main_defaults_to_dry_run(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(md, '_live_provider', side_effect=AssertionError('provider loaded')), \
                redirect_stdout(out), redirect_stderr(err):
            code = md.main(['--vault', str(self.vault)])
        self.assertEqual(code, 0)
        self.assertIn('[dry-run] planned=1 no AI calls made', out.getvalue())

    def test_only_approved_proposals_are_processed(self):
        set_proposal_status(self.vault, ASYNC_A, ASYNC_B, 'rejected')
        counts, lines = md.run_generate(str(self.vault), False, 3, 0.05)
        self.assertEqual(counts['planned'], 1)
        self.assertFalse(any(ASYNC_A in line for line in lines))

    def test_path_outside_links_is_refused_without_a_call(self):
        path, _ = proposal_path(self.vault, PASTA_A, PASTA_B)
        path.write_text(path.read_text(encoding='utf-8').replace('links/', 'curated/', 1), encoding='utf-8')
        api = FakeApi()
        counts, _ = self.run_live(api)
        self.assertEqual(api.calls, 0)
        self.assertEqual(counts['skipped'], 1)
        self.assertEqual(self.draft_files(), [])


class TestLiveGeneration(MergeDraftsBase):
    def test_live_draft_has_frontmatter_sources_urls_and_marked_ai_section(self):
        api = FakeApi(cost=0.002)
        counts, _ = self.run_live(api)
        self.assertEqual((counts['drafted'], counts['calls']), (1, 1))
        draft = (self.drafts / (self.pasta_id + '.md')).read_text(encoding='utf-8')
        fm = lp.parse_frontmatter(draft)
        self.assertEqual(fm['status'], 'pending_review')
        self.assertIs(fm['ai_augmented'], True)
        self.assertEqual(fm['model'], ai_notes.NOTE_MODEL)
        self.assertEqual(fm['proposal_id'], self.pasta_id)
        self.assertAlmostEqual(fm['cost_usd'], 0.002)
        self.assertEqual(len(fm['sources']), 2)
        self.assertIn('[[links/', draft)
        self.assertIn('https://example.com/article', draft)
        self.assertIn(md.AI_BEGIN.format(self.pasta_id), draft)
        self.assertIn('AI 병합 본문', draft)
        self.assertIn(md.AI_END.format(self.pasta_id), draft)

    def test_request_uses_ai_notes_payload_and_carries_both_originals(self):
        api = FakeApi()
        self.run_live(api)
        payload = api.payloads[0]
        self.assertEqual(payload['model'], ai_notes.NOTE_MODEL)
        user = payload['messages'][1]['content']
        self.assertIn(PASTA_A, user)
        self.assertIn(PASTA_B, user)
        self.assertEqual(user.count('<note id='), 2)

    def test_max_drafts_stops_the_loop(self):
        set_proposal_status(self.vault, ASYNC_A, ASYNC_B, 'approved')
        api = FakeApi()
        counts, _ = self.run_live(api, max_drafts=1)
        self.assertEqual(counts['planned'], 2)
        self.assertEqual((counts['drafted'], api.calls), (1, 1))
        self.assertEqual(counts['stop'], 'max_drafts')
        self.assertEqual(len(self.draft_files()), 1)

    def test_max_cost_stops_before_a_call_that_would_exceed_cap(self):
        set_proposal_status(self.vault, ASYNC_A, ASYNC_B, 'approved')
        api = FakeApi(cost=0.02)
        counts, _ = self.run_live(api, max_drafts=5, max_cost=0.03)
        self.assertEqual(api.calls, 1)
        self.assertEqual(counts['stop'], 'max_cost')
        self.assertEqual(len(self.draft_files()), 1)

    def test_overshoot_after_first_real_call_stops_run_and_keeps_the_draft(self):
        set_proposal_status(self.vault, ASYNC_A, ASYNC_B, 'approved')
        api = FakeApi(cost=0.045)  # above the reservation (about 0.038 for a 2000-token completion)
        counts, lines = self.run_live(api, max_drafts=5, max_cost=0.2)
        self.assertEqual(api.calls, 1)
        self.assertEqual(counts['stop'], 'overshoot')
        self.assertEqual(counts['drafted'], 1)
        self.assertAlmostEqual(counts['spent_usd'], 0.045)
        self.assertTrue(any(line.startswith('overshoot for') for line in lines))

    def test_max_cost_stops_before_a_call_that_would_exceed_cap(self):
        set_proposal_status(self.vault, ASYNC_A, ASYNC_B, 'approved')
        api = FakeApi(cost=0.02)
        counts, _ = self.run_live(api, max_drafts=5, max_cost=0.03)
        self.assertEqual(api.calls, 1)
        self.assertEqual(counts['stop'], 'max_cost')
        self.assertEqual(len(self.draft_files()), 1)

    def test_zero_cost_cap_makes_no_call(self):
        api = FakeApi()
        counts, _ = self.run_live(api, max_cost=0)
        self.assertEqual(api.calls, 0)
        self.assertEqual(counts['stop'], 'max_cost')

    def test_persistent_failure_retries_once_and_writes_nothing(self):
        api = FakeApi(fail_times=99)
        counts, _ = self.run_live(api, max_cost=0.2)
        self.assertEqual(api.calls, md.MAX_ATTEMPTS)
        self.assertEqual((counts['failed'], counts['drafted']), (1, 0))
        self.assertEqual(self.draft_files(), [])

    def test_truncated_reply_counts_as_failure_and_writes_nothing(self):
        api = FakeApi(finish_reason='length')
        counts, _ = self.run_live(api, max_cost=0.2)
        self.assertEqual(api.calls, md.MAX_ATTEMPTS)
        self.assertEqual(self.draft_files(), [])
        self.assertEqual(counts['failed'], 1)

    def test_single_failure_then_success_within_one_retry(self):
        api = FakeApi(fail_times=1)
        counts, _ = self.run_live(api, max_cost=0.2)
        self.assertEqual((api.calls, counts['drafted']), (2, 1))
        self.assertEqual(self.draft_files(), [self.pasta_id + '.md'])

    def test_rerun_does_not_redo_existing_drafts(self):
        self.run_live(FakeApi())
        api = FakeApi()
        counts, _ = self.run_live(api)
        self.assertEqual((api.calls, counts['planned']), (0, 0))

    def test_writes_stay_inside_merge_drafts(self):
        before = snapshot(self.vault)
        self.run_live(FakeApi())
        after = snapshot(self.vault)
        added = set(after) - set(before)
        self.assertEqual(added, {'LinkCollect/curated/_inbox/merge_drafts/' + self.pasta_id + '.md',
                                 '.linkcollect/merge_spend.json', '.linkcollect/.merge_spend.lock'})
        self.assertEqual({k for k in before if before[k] != after.get(k)}, set())

    def test_main_live_uses_provider_seam_and_reports_counts(self):
        out = io.StringIO()
        with mock.patch.object(md, '_live_provider', return_value=(FakeApi(), {})), redirect_stdout(out):
            code = md.main(['--vault', str(self.vault), '--live'])
        self.assertEqual(code, 0)
        self.assertIn('live planned=1 drafted=1', out.getvalue())

    def test_live_and_accept_together_are_refused(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            md.main(['--vault', str(self.vault), '--live', '--accept', self.pasta_id])


class TestAccept(MergeDraftsBase):
    def setUp(self):
        super().setUp()
        self.run_live(FakeApi())
        self.draft = self.drafts / (self.pasta_id + '.md')

    def test_accept_copies_approved_draft_and_marks_applied(self):
        set_draft_status(self.draft, 'approved')
        approved_text = self.draft.read_text(encoding='utf-8')
        rel = md.run_accept(str(self.vault), self.pasta_id)
        self.assertTrue(rel.startswith('curated/merged/') and rel.endswith('.md'))
        target = self.base / rel
        self.assertEqual(target.read_text(encoding='utf-8'), approved_text)
        self.assertEqual(lp.parse_frontmatter(self.draft.read_text(encoding='utf-8'))['status'], 'applied')
        with self.assertRaises(ValueError):
            md.run_accept(str(self.vault), self.pasta_id)

    def test_accept_refuses_pending_review_draft(self):
        with self.assertRaises(ValueError):
            md.run_accept(str(self.vault), self.pasta_id)
        self.assertFalse((self.base / 'curated' / 'merged').exists())

    def test_accept_never_overwrites_existing_curated_note(self):
        set_draft_status(self.draft, 'approved')
        title = lp.parse_frontmatter(self.draft.read_text(encoding='utf-8'))['title']
        merged = self.base / 'curated' / 'merged'
        merged.mkdir(parents=True)
        slug = md.oe.safe_slug(title, fallback='merged')
        (merged / (slug + '.md')).write_text('USER NOTE', encoding='utf-8')
        with self.assertRaises(FileExistsError):
            md.run_accept(str(self.vault), self.pasta_id)
        self.assertEqual((merged / (slug + '.md')).read_text(encoding='utf-8'), 'USER NOTE')
        self.assertEqual(lp.parse_frontmatter(self.draft.read_text(encoding='utf-8'))['status'], 'approved')

    def test_accept_rejects_malformed_id(self):
        with self.assertRaises(ValueError):
            md.run_accept(str(self.vault), '../../etc')


if __name__ == '__main__':
    unittest.main()
