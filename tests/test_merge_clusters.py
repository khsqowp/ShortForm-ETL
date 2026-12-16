import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import ai_notes
import link_clusters as lc
import link_proposals as lp
import merge_drafts as md
from test_link_clusters import build_topic_vault, cluster_by_members, cluster_files, read_index, run_clusters
from test_link_proposals import set_status, snapshot
from test_merge_drafts import FakeApi

PASTA = frozenset({'p0', 'p1', 'p2', 'p3'})
PYTHON = frozenset({'y0', 'y1', 'y2', 'y3'})


class ClusterDraftBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = build_topic_vault(Path(self._tmp.name))
        self.base = self.vault / 'LinkCollect'
        self.drafts = self.base / 'curated' / '_inbox' / 'merge_drafts'
        run_clusters(self.vault)
        self.pasta_path = self.cluster_path(PASTA)
        self.cid = lp.parse_frontmatter(self.pasta_path.read_text(encoding='utf-8'))['cluster_id']

    def tearDown(self):
        self._tmp.cleanup()

    def cluster_path(self, members):
        for path in cluster_files(self.vault):
            if frozenset(lp.parse_frontmatter(path.read_text(encoding='utf-8'))['members']) == members:
                return path
        raise AssertionError('missing cluster')

    def approve(self, members):
        set_status(self.cluster_path(members), 'approved')

    def run_live(self, api, max_drafts=3, max_cost=0.05, daily_max_drafts=10, window=(800, 2500)):
        return md.run_generate(str(self.vault), True, max_drafts, max_cost, api_json_fn=api, config={},
                               created='2026-12-16T00:00:00', daily_max_cost=1.0,
                               daily_max_drafts=daily_max_drafts, today='2026-12-16', window=window)

    def draft_files(self):
        return sorted(p.name for p in self.drafts.glob('*.md')) if self.drafts.is_dir() else []


class TestClusterSelection(ClusterDraftBase):
    def test_pending_cluster_is_not_planned(self):
        counts, lines = md.run_generate(str(self.vault), False, 3, 0.05)
        self.assertEqual(counts['planned'], 0)
        self.assertEqual(lines, [])

    def test_approved_cluster_is_planned_in_dry_run_without_calls(self):
        self.approve(PASTA)
        before = snapshot(self.vault)
        with mock.patch.object(ai_notes, 'chat_completion', side_effect=AssertionError('called')) as call:
            counts, lines = md.run_generate(str(self.vault), False, 3, 0.05)
        self.assertEqual(call.call_count, 0)
        self.assertEqual(counts['planned'], 1)
        self.assertTrue(lines[0].startswith('[dry-run] would draft ' + self.cid))
        self.assertEqual(snapshot(self.vault), before)

    def test_rejected_cluster_is_not_planned(self):
        set_status(self.pasta_path, 'rejected')
        counts, _ = md.run_generate(str(self.vault), False, 3, 0.05)
        self.assertEqual(counts['planned'], 0)

    def test_two_note_cluster_file_is_never_drafted(self):
        (self.base / 'curated' / '_inbox' / 'clusters' / 'small.md').write_text(
            '---\ncluster_id: "0123456789abcdef"\nstatus: "approved"\nnotes:\n  - "links/p0"\n  - "links/p1"\n'
            'titles:\n  - "a"\n  - "b"\n---\n', encoding='utf-8')
        counts, _ = md.run_generate(str(self.vault), False, 3, 0.05)
        self.assertEqual(counts['planned'], 0)


class TestClusterLiveDraft(ClusterDraftBase):
    def setUp(self):
        super().setUp()
        self.approve(PASTA)

    def test_draft_keeps_every_member_link_url_and_marks_ai_text(self):
        counts, _ = self.run_live(FakeApi(cost=0.002))
        self.assertEqual((counts['drafted'], counts['calls']), (1, 1))
        text = (self.drafts / (self.cid + '.md')).read_text(encoding='utf-8')
        fm = lp.parse_frontmatter(text)
        self.assertEqual(fm['cluster_id'], self.cid)
        self.assertNotIn('proposal_id', fm)
        self.assertEqual(fm['status'], 'pending_review')
        self.assertIs(fm['ai_augmented'], True)
        self.assertEqual(len(fm['sources']), 4)
        for n in range(4):
            self.assertIn('[[links/p{}|'.format(n), text)
            self.assertIn('https://e.com/p{}'.format(n), text)
        self.assertIn(md.AI_BEGIN.format(self.cid), text)
        self.assertIn(md.AI_END.format(self.cid), text)
        self.assertIn('AI 병합 본문', text)

    def test_prompt_carries_default_and_overridden_size_window(self):
        api = FakeApi()
        self.run_live(api)
        system = api.payloads[0]['messages'][0]['content']
        self.assertIn('800', system)
        self.assertIn('2500', system)
        self.assertEqual(api.payloads[0]['messages'][1]['content'].count('<note id='), 4)

    def test_window_override_reaches_the_prompt(self):
        api = FakeApi()
        self.run_live(api, window=(150, 320))
        system = api.payloads[0]['messages'][0]['content']
        self.assertIn('150', system)
        self.assertIn('320', system)

    def test_daily_draft_cap_is_shared_between_cluster_and_pair_work(self):
        self.approve(PYTHON)
        api = FakeApi()
        counts, _ = self.run_live(api, daily_max_drafts=1)
        self.assertEqual((counts['drafted'], api.calls), (1, 1))
        self.assertEqual(counts['stop'], 'daily_drafts')

    def test_rerun_does_not_redraft(self):
        self.run_live(FakeApi())
        api = FakeApi()
        counts, _ = self.run_live(api)
        self.assertEqual((api.calls, counts['planned']), (0, 0))

    def test_writes_stay_inside_merge_drafts_and_ledger(self):
        before = snapshot(self.vault)
        self.run_live(FakeApi())
        after = snapshot(self.vault)
        added = set(after) - set(before)
        self.assertEqual(added, {'LinkCollect/curated/_inbox/merge_drafts/' + self.cid + '.md',
                                 '.linkcollect/merge_spend.json', '.linkcollect/.merge_spend.lock'})
        self.assertEqual({k for k in before if before[k] != after.get(k)}, set())

    def test_failure_writes_no_draft(self):
        counts, _ = self.run_live(FakeApi(fail_times=99), max_cost=0.2)
        self.assertEqual((counts['failed'], counts['drafted']), (1, 0))
        self.assertEqual(self.draft_files(), [])


class TestClusterAccept(ClusterDraftBase):
    def setUp(self):
        super().setUp()
        self.approve(PASTA)
        self.run_live(FakeApi())
        self.draft = self.drafts / (self.cid + '.md')
        from test_merge_drafts import set_draft_status
        set_draft_status(self.draft, 'approved')

    def test_accept_places_note_and_marks_cluster_applied(self):
        rel = md.run_accept(str(self.vault), self.cid)
        self.assertTrue(rel.startswith('curated/merged/'))
        self.assertEqual(lp.parse_frontmatter(self.draft.read_text(encoding='utf-8'))['status'], 'applied')
        self.assertEqual(lp.parse_frontmatter(self.pasta_path.read_text(encoding='utf-8'))['status'], 'applied')
        self.assertEqual(read_index(self.vault)[self.cid]['status'], 'applied')

    def test_applied_cluster_is_not_redrafted_or_reset_by_rerun(self):
        md.run_accept(str(self.vault), self.cid)
        run_clusters(self.vault)
        api = FakeApi()
        counts, _ = self.run_live(api)
        self.assertEqual((api.calls, counts['planned']), (0, 0))
        self.assertEqual(lp.parse_frontmatter(self.pasta_path.read_text(encoding='utf-8'))['status'], 'applied')

    def test_accept_refuses_to_overwrite_an_existing_merged_note(self):
        title = lp.parse_frontmatter(self.draft.read_text(encoding='utf-8'))['title']
        merged = self.base / 'curated' / 'merged'
        merged.mkdir(parents=True)
        (merged / (md.oe.safe_slug(title, fallback='merged') + '.md')).write_text('USER NOTE', encoding='utf-8')
        with self.assertRaises(FileExistsError):
            md.run_accept(str(self.vault), self.cid)
        self.assertEqual(lp.parse_frontmatter(self.pasta_path.read_text(encoding='utf-8'))['status'], 'approved')

    def test_cluster_members_map_is_unchanged_after_accept(self):
        before = cluster_by_members(self.vault)
        md.run_accept(str(self.vault), self.cid)
        self.assertEqual(sorted(map(sorted, cluster_by_members(self.vault))), sorted(map(sorted, before)))


if __name__ == '__main__':
    unittest.main()
