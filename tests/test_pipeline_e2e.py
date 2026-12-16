import io
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import knowledge_size as ks
import link_clusters as lc
import link_proposals as lp
import merge_drafts as md
import split_drafts as sd
import vault_pipeline as vp
from test_link_clusters import build_topic_vault
from test_link_proposals import set_status, snapshot
from test_merge_drafts import FakeApi, set_draft_status
from test_split_drafts import SplitApi

ALLOWED_PREFIXES = (
    'LinkCollect/curated/_inbox/proposals/', 'LinkCollect/curated/_inbox/clusters/',
    'LinkCollect/curated/_inbox/merge_drafts/', 'LinkCollect/curated/_inbox/split_drafts/',
    'LinkCollect/curated/connections/', 'LinkCollect/curated/merged/', 'LinkCollect/curated/_archive/',
    '.linkcollect/',
)
LONG_BODY = '문단 내용이 길게 이어진다. ' * 200  # about 2,800 characters: over the 2,500 window


def run_cli(main, *argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    assert code == 0, out.getvalue()
    return out.getvalue()


class TestFullCycle(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = build_topic_vault(Path(self._tmp.name))
        self.base = self.vault / 'LinkCollect'
        self.cdir = self.base / 'curated' / '_inbox' / 'clusters'
        self.pdir = self.base / 'curated' / '_inbox' / 'proposals'
        self.drafts = self.base / 'curated' / '_inbox' / 'merge_drafts'
        self.merged = self.base / 'curated' / 'merged'
        self.generated_before = {k: v for k, v in snapshot(self.vault).items() if k.startswith('LinkCollect/generated/')}
        self.before = snapshot(self.vault)

    def tearDown(self):
        self._tmp.cleanup()

    def stages(self):
        return vp.collect(self.vault, (ks.TARGET_MIN_CHARS, ks.TARGET_MAX_CHARS))

    def test_export_propose_cluster_approve_merge_accept_split_accept(self):
        # 1. propose connections and topic clusters (no AI, no cost)
        run_cli(lp.main, '--vault', str(self.vault))
        run_cli(lc.main, '--vault', str(self.vault))
        self.assertEqual(self.stages()['clusters'], Counter(pending=2))
        self.assertIn('review pending proposals', vp.next_action(self.stages(), self.vault))

        # 2. review: approve the pasta cluster, reject the python one
        cluster_files = sorted(self.cdir.glob('*.md'))
        pasta = next(p for p in cluster_files if 'p0' in lp.parse_frontmatter(p.read_text(encoding='utf-8'))['members'])
        other = next(p for p in cluster_files if p != pasta)
        set_status(pasta, 'approved')
        set_status(other, 'rejected')
        cid = lp.parse_frontmatter(pasta.read_text(encoding='utf-8'))['cluster_id']
        for path in sorted(self.pdir.glob('*.md')):
            set_status(path, 'rejected')

        # 3. merge draft from the approved cluster: dry-run first, then live with the mock
        self.assertEqual(self.stages()['waiting_for_draft'], 1)
        with mock.patch.object(md, '_live_provider', side_effect=AssertionError('provider loaded')):
            run_cli(md.main, '--vault', str(self.vault))
        api = FakeApi(body=LONG_BODY, cost=0.002)
        counts, _ = md.run_generate(str(self.vault), True, 3, 0.05, api_json_fn=api, config={},
                                    created='2026-12-16T00:00:00', today='2026-12-16')
        self.assertEqual((counts['drafted'], api.calls), (1, 1))
        draft = self.drafts / (cid + '.md')
        set_draft_status(draft, 'approved')

        # 4. accept the merged note: it is over the window, so it shows up for the split step
        target = md.run_accept(str(self.vault), cid)
        self.assertTrue(target.startswith('curated/merged/'))
        self.assertEqual(self.stages()['merged']['over'], 1)
        parent_stem = Path(target).stem

        # 5. split drafts: dry-run lists the parent, live writes two parts
        with mock.patch.object(md, '_live_provider', side_effect=AssertionError('provider loaded')):
            self.assertIn('would split ' + parent_stem, run_cli(sd.main, '--vault', str(self.vault)))
        split_api = SplitApi()
        counts, _ = sd.run_split(str(self.vault), True, 3, 0.2, api_json_fn=split_api, config={},
                                 created='2026-12-16T00:00:00', today='2026-12-16')
        self.assertEqual((counts['drafted'], split_api.calls), (1, 1))
        parts = sorted((self.base / 'curated' / '_inbox' / 'split_drafts' / parent_stem).glob('part-*.md'))
        self.assertEqual(len(parts), 2)
        for part in parts:
            text = part.read_text(encoding='utf-8')
            self.assertEqual(ks.band(ks.measure(text)), 'within', part.name)
            for url in ('https://e.com/p0', 'https://e.com/p3'):
                self.assertIn(url, text)
        self.assertEqual(self.stages()['split'], Counter(pending=1))

        # 6. accept the split: parts go into merged/, the parent is archived
        for part in parts:
            set_status_text = part.read_text(encoding='utf-8').replace('status: "pending_review"', 'status: "approved"', 1)
            part.write_text(set_status_text, encoding='utf-8')
        sd.run_accept(str(self.vault), parent_stem)
        stages = self.stages()
        self.assertEqual(stages['merged']['over'], 0)
        self.assertEqual(stages['split'], Counter(applied=1))
        self.assertEqual(stages['clusters'], Counter(applied=1, rejected=1))
        self.assertFalse((self.merged / (parent_stem + '.md')).exists())
        self.assertTrue((self.base / 'curated' / '_archive' / (parent_stem + '.md')).is_file())
        self.assertEqual(sorted(p.name for p in self.merged.glob('*-part-*.md')),
                         [parent_stem + '-part-1.md', parent_stem + '-part-2.md'])

    def test_every_step_writes_only_allowed_places_and_never_touches_generated(self):
        run_cli(lp.main, '--vault', str(self.vault))
        run_cli(lc.main, '--vault', str(self.vault))
        for path in sorted(self.cdir.glob('*.md')):
            set_status(path, 'approved')
        md.run_generate(str(self.vault), True, 3, 0.05, api_json_fn=FakeApi(body=LONG_BODY), config={},
                        created='2026-12-16T00:00:00', today='2026-12-16')
        for path in sorted(self.drafts.glob('*.md')):
            set_draft_status(path, 'approved')
            md.run_accept(str(self.vault), path.stem)
        sd.run_split(str(self.vault), True, 3, 0.2, api_json_fn=SplitApi(), config={},
                     created='2026-12-16T00:00:00', today='2026-12-16')
        added = set(snapshot(self.vault)) - set(self.before)
        self.assertTrue(added)
        for rel in added:
            self.assertTrue(rel.startswith(ALLOWED_PREFIXES), rel)
        generated_after = {k: v for k, v in snapshot(self.vault).items() if k.startswith('LinkCollect/generated/')}
        self.assertEqual(generated_after, self.generated_before)

    def test_rerunning_the_whole_chain_is_a_no_op(self):
        run_cli(lp.main, '--vault', str(self.vault))
        run_cli(lc.main, '--vault', str(self.vault))
        for path in sorted(self.cdir.glob('*.md')):
            set_status(path, 'approved')
        md.run_generate(str(self.vault), True, 3, 0.05, api_json_fn=FakeApi(body=LONG_BODY), config={},
                        created='2026-12-16T00:00:00', today='2026-12-16')
        for path in sorted(self.drafts.glob('*.md')):
            set_draft_status(path, 'approved')
            md.run_accept(str(self.vault), path.stem)
        before = snapshot(self.vault)
        run_cli(lp.main, '--vault', str(self.vault))
        run_cli(lc.main, '--vault', str(self.vault))
        api = FakeApi(body=LONG_BODY)
        counts, _ = md.run_generate(str(self.vault), True, 3, 0.05, api_json_fn=api, config={},
                                    created='2026-12-16T00:00:00', today='2026-12-16')
        self.assertEqual((api.calls, counts['planned']), (0, 0))
        applied = {k: v for k, v in snapshot(self.vault).items() if k in before and before[k] != v}
        self.assertEqual(applied, {})


if __name__ == '__main__':
    unittest.main()
