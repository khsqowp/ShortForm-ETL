import io
import json
import unittest
from contextlib import redirect_stdout

import link_proposals as lp
import merge_drafts as md
from test_merge_drafts import PASTA_A, PASTA_B, FakeApi, MergeDraftsBase, proposal_path, set_draft_status


def run_lp(vault, *extra):
    out = io.StringIO()
    with redirect_stdout(out):
        code = lp.main(['--vault', str(vault)] + list(extra))
    assert code == 0, out.getvalue()
    return out.getvalue().strip()


class TestStatusInterplay(MergeDraftsBase):
    def pair_files(self, a_title, b_title):
        """Proposal md files and index rows that belong to one title pair."""
        pdir = self.base / 'curated' / '_inbox' / 'proposals'
        files = []
        for path in sorted(pdir.glob('*.md')):
            fm = lp.parse_frontmatter(path.read_text(encoding='utf-8'))
            if {fm.get('a_title'), fm.get('b_title')} == {a_title, b_title}:
                files.append(path)
        index = {}
        index_path = pdir / lp.PROPOSALS_INDEX
        if index_path.is_file():
            for line in index_path.read_text(encoding='utf-8').splitlines():
                rec = json.loads(line)
                if {rec['a_title'], rec['b_title']} == {a_title, b_title}:
                    index[rec['proposal_id']] = rec['status']
        return files, index

    def status_of(self, a_title, b_title):
        _, fm = proposal_path(self.vault, a_title, b_title)
        return fm['status']

    def connection_files(self):
        cdir = self.base / 'curated' / 'connections'
        return sorted(cdir.glob('*.md')) if cdir.is_dir() else []

    def test_accept_then_repropose_keeps_approved_without_a_new_pending(self):
        self.run_live(FakeApi())
        draft = self.drafts / (self.pasta_id + '.md')
        set_draft_status(draft, 'approved')
        md.run_accept(str(self.vault), self.pasta_id)
        run_lp(self.vault)
        files, index = self.pair_files(PASTA_A, PASTA_B)
        self.assertEqual(len(files), 1)
        self.assertEqual(self.status_of(PASTA_A, PASTA_B), 'approved')
        self.assertEqual(index, {self.pasta_id: 'approved'})

    def test_accept_then_apply_creates_connection_once_and_is_idempotent(self):
        self.run_live(FakeApi())
        set_draft_status(self.drafts / (self.pasta_id + '.md'), 'approved')
        md.run_accept(str(self.vault), self.pasta_id)
        first = run_lp(self.vault, '--apply')
        self.assertIn('applied=1', first)
        self.assertEqual(self.status_of(PASTA_A, PASTA_B), 'applied')
        self.assertEqual(len(self.connection_files()), 1)
        second = run_lp(self.vault, '--apply')
        self.assertIn('approved=0', second)
        self.assertEqual(len(self.connection_files()), 1)
        self.assertEqual(self.status_of(PASTA_A, PASTA_B), 'applied')

    def test_repropose_after_apply_never_regresses_applied_to_pending(self):
        self.run_live(FakeApi())
        set_draft_status(self.drafts / (self.pasta_id + '.md'), 'approved')
        md.run_accept(str(self.vault), self.pasta_id)
        run_lp(self.vault, '--apply')
        run_lp(self.vault)
        run_lp(self.vault, '--min-score', '0.0')
        self.assertEqual(self.status_of(PASTA_A, PASTA_B), 'applied')
        files, index = self.pair_files(PASTA_A, PASTA_B)
        self.assertEqual(len(files), 1)
        self.assertEqual(index, {self.pasta_id: 'applied'})

    def test_deleted_approved_proposal_is_not_recreated_as_pending(self):
        run_lp(self.vault)  # the index learns the approval on the next propose run
        path, fm = proposal_path(self.vault, PASTA_A, PASTA_B)
        path.unlink()
        run_lp(self.vault)
        files, index = self.pair_files(PASTA_A, PASTA_B)
        self.assertEqual(files, [])
        self.assertEqual(index, {fm['proposal_id']: 'approved'})

    def test_deleted_applied_proposal_is_not_recreated(self):
        self.run_live(FakeApi())
        set_draft_status(self.drafts / (self.pasta_id + '.md'), 'approved')
        md.run_accept(str(self.vault), self.pasta_id)
        run_lp(self.vault, '--apply')
        path, _ = proposal_path(self.vault, PASTA_A, PASTA_B)
        path.unlink()
        run_lp(self.vault)
        files, index = self.pair_files(PASTA_A, PASTA_B)
        self.assertEqual(files, [])
        self.assertEqual(index, {self.pasta_id: 'applied'})

    def test_accepted_merge_is_not_redrafted_or_reproposed_after_delete(self):
        self.run_live(FakeApi())
        set_draft_status(self.drafts / (self.pasta_id + '.md'), 'approved')
        md.run_accept(str(self.vault), self.pasta_id)
        api = FakeApi()
        counts, _ = self.run_live(api)
        self.assertEqual((api.calls, counts['planned']), (0, 0))
        path, _ = proposal_path(self.vault, PASTA_A, PASTA_B)
        path.unlink()
        run_lp(self.vault)
        files, _ = self.pair_files(PASTA_A, PASTA_B)
        self.assertEqual(files, [])

    def test_full_cycle_statuses_move_forward_only(self):
        seen = []
        seen.append(self.status_of(PASTA_A, PASTA_B))  # approved (set in setUp)
        self.run_live(FakeApi())
        draft = self.drafts / (self.pasta_id + '.md')
        set_draft_status(draft, 'approved')
        md.run_accept(str(self.vault), self.pasta_id)
        run_lp(self.vault, '--apply')
        seen.append(self.status_of(PASTA_A, PASTA_B))
        run_lp(self.vault)
        run_lp(self.vault, '--apply')
        seen.append(self.status_of(PASTA_A, PASTA_B))
        order = {'pending': 0, 'approved': 1, 'applied': 2}
        self.assertEqual(seen, ['approved', 'applied', 'applied'])
        self.assertEqual([order[s] for s in seen], sorted(order[s] for s in seen))
        draft_fm = lp.parse_frontmatter(draft.read_text(encoding='utf-8'))
        self.assertEqual(draft_fm['status'], 'applied')
        self.assertEqual(self.draft_files(), [self.pasta_id + '.md'])


if __name__ == '__main__':
    unittest.main()
