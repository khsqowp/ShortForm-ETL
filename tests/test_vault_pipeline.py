import io
import tempfile
from collections import Counter
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import link_clusters as lc
import link_proposals as lp
import vault_pipeline as vp
from test_link_clusters import build_topic_vault
from test_link_proposals import set_status, snapshot

WINDOW = (800, 2500)


def run_plan(vault, command='plan'):
    out = io.StringIO()
    with redirect_stdout(out):
        code = vp.main([command, '--vault', str(vault)])
    assert code == 0, out.getvalue()
    return out.getvalue()


class TestPipelineStatus(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = build_topic_vault(Path(self._tmp.name))

    def tearDown(self):
        self._tmp.cleanup()

    def test_first_run_recommends_building_proposals_and_clusters(self):
        out = run_plan(self.vault)
        self.assertIn('generated       9', out)
        self.assertIn('next: run link_proposals.py and link_clusters.py', out)

    def test_counts_per_stage_after_proposals_and_clusters(self):
        with redirect_stdout(io.StringIO()):
            lp.main(['--vault', str(self.vault)])
        with redirect_stdout(io.StringIO()):
            lc.main(['--vault', str(self.vault)])
        stages = vp.collect(self.vault, WINDOW)
        self.assertGreater(stages['proposals']['pending'], 0)
        self.assertEqual(stages['clusters'], {'pending': 2})
        self.assertEqual(stages['waiting_for_draft'], 0)
        self.assertEqual(stages['merged'], {'under': 0, 'within': 0, 'over': 0})
        self.assertIn('next: review pending proposals', run_plan(self.vault))

    def test_approved_cluster_is_waiting_for_a_draft(self):
        with redirect_stdout(io.StringIO()):
            lc.main(['--vault', str(self.vault)])
        cdir = self.vault / 'LinkCollect' / 'curated' / '_inbox' / 'clusters'
        for path in sorted(cdir.glob('*.md')):
            set_status(path, 'approved')
        with redirect_stdout(io.StringIO()):
            lp.main(['--vault', str(self.vault)])
        for path in sorted((self.vault / 'LinkCollect' / 'curated' / '_inbox' / 'proposals').glob('*.md')):
            set_status(path, 'rejected')
        stages = vp.collect(self.vault, WINDOW)
        self.assertEqual(stages['waiting_for_draft'], 2)
        self.assertIn('dry-run then draft: merge_drafts.py', vp.next_action(stages, self.vault))

    def test_oversize_merged_note_is_reported_and_routed_to_split(self):
        merged = self.vault / 'LinkCollect' / 'curated' / 'merged'
        merged.mkdir(parents=True)
        (merged / 'huge.md').write_text('---\ntitle: "h"\n---\n\n' + '가' * 3000, encoding='utf-8')
        (merged / 'ok.md').write_text('---\ntitle: "o"\n---\n\n' + '가' * 1000, encoding='utf-8')
        stages = vp.collect(self.vault, WINDOW)
        self.assertEqual(stages['merged'], {'under': 0, 'within': 1, 'over': 1})
        stages_no_queue = dict(stages, proposals=Counter(applied=1), clusters=Counter(applied=1))
        self.assertIn('split_drafts.py', vp.next_action(stages_no_queue, self.vault))

    def test_plan_reports_a_custom_window(self):
        merged = self.vault / 'LinkCollect' / 'curated' / 'merged'
        merged.mkdir(parents=True)
        (merged / 'n.md').write_text('---\ntitle: "n"\n---\n\n' + '가' * 300, encoding='utf-8')
        self.assertEqual(vp.collect(self.vault, (100, 200))['merged']['over'], 1)
        self.assertEqual(vp.collect(self.vault, WINDOW)['merged']['under'], 1)

    def test_status_and_plan_write_nothing(self):
        before = snapshot(self.vault)
        run_plan(self.vault, 'status')
        run_plan(self.vault, 'plan')
        self.assertEqual(snapshot(self.vault), before)

    def test_status_has_no_next_line_but_plan_does(self):
        self.assertNotIn('next:', run_plan(self.vault, 'status'))
        self.assertIn('next:', run_plan(self.vault, 'plan'))

    def test_vault_without_linkcollect_is_an_error(self):
        empty = Path(tempfile.mkdtemp())
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(vp.main(['status', '--vault', str(empty)]), 1)
        self.assertIn('vault_pipeline error', err.getvalue())

    def test_bad_window_is_refused(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            vp.main(['status', '--vault', str(self.vault), '--target-min-chars', '900', '--target-max-chars', '100'])


if __name__ == '__main__':
    unittest.main()
