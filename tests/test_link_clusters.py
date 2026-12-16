import io
import json
import random
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import link_clusters as lc
import link_proposals as lp
import obsidian_export
from test_link_proposals import set_status, snapshot
from test_obsidian_export import create_fixture_db, insert_sample_job


def build_topic_vault(root, pasta=4, python=4, with_investment=True):
    """Synthetic vault: `pasta` food notes and `python` development notes sharing topic vocabulary."""
    db_path = Path(root) / 'src.sqlite3'
    conn = create_fixture_db(db_path)
    for i in range(pasta):
        insert_sample_job(conn, 'p{}'.format(i), title='파스타 맛집 {} 추천'.format(i), category='food',
                          url='https://e.com/p{}'.format(i), tags=['맛집', '파스타'],
                          cleaned_content='홍대 파스타 맛집 식당 {} 웨이팅 가격'.format(i))
    for i in range(python):
        insert_sample_job(conn, 'y{}'.format(i), title='asyncio 튜토리얼 {}'.format(i), category='development',
                          url='https://e.com/y{}'.format(i), tags=['python', 'async'],
                          cleaned_content='event loop coroutine {}'.format(i))
    insert_sample_job(conn, 't1', title='여행 준비물', category='travel', url='https://e.com/t', tags=['여행'])
    if with_investment:
        insert_sample_job(conn, 'inv1', title='주식 투자 전략 파스타', category='investment',
                          url='https://e.com/inv', tags=['맛집', '파스타'])
    conn.close()
    vault = Path(root) / 'vault'
    vault.mkdir()
    obsidian_export.export_vault(str(db_path), str(vault))
    return vault


def cluster_dir(vault):
    return vault / 'LinkCollect' / 'curated' / '_inbox' / 'clusters'


def cluster_files(vault):
    d = cluster_dir(vault)
    return sorted(d.glob('*.md')) if d.is_dir() else []


def read_index(vault):
    path = cluster_dir(vault) / lc.CLUSTERS_INDEX
    if not path.is_file():
        return {}
    return {row['cluster_id']: row for row in (json.loads(l) for l in path.read_text(encoding='utf-8').splitlines() if l.strip())}


def cluster_by_members(vault):
    """{frozenset(member ids): frontmatter} for every cluster file."""
    return {frozenset(lp.parse_frontmatter(p.read_text(encoding='utf-8'))['members']):
            lp.parse_frontmatter(p.read_text(encoding='utf-8')) for p in cluster_files(vault)}


def run_clusters(vault, *extra):
    out = io.StringIO()
    with redirect_stdout(out):
        code = lc.main(['--vault', str(vault)] + list(extra))
    assert code == 0, out.getvalue()
    return out.getvalue().strip()


def cand(a, b, score):
    return {'a': a, 'b': b, 'score': score, 'a_note': 'links/' + a, 'b_note': 'links/' + b,
            'a_title': a, 'b_title': b}


class TestJoinGroups(unittest.TestCase):
    def chain(self):
        edges = [cand('a', 'b', 0.9), cand('b', 'c', 0.8), cand('c', 'd', 0.7), cand('d', 'e', 0.6), cand('x', 'y', 0.5)]
        return {(e['a'], e['b']): e for e in edges}

    def test_size_cap_and_min_size(self):
        groups = lc.join_groups(self.chain(), max_group=3, min_size=3)
        self.assertEqual(groups, [(['a', 'b', 'c'], 0.85)])

    def test_pairs_are_kept_when_min_size_is_two(self):
        groups = lc.join_groups(self.chain(), max_group=2, min_size=2)
        self.assertEqual([m for m, _ in groups], [['a', 'b'], ['c', 'd'], ['x', 'y']])

    def test_result_does_not_depend_on_candidate_order(self):
        base = self.chain()
        items = list(base.items())
        random.Random(7).shuffle(items)
        self.assertEqual(lc.join_groups(dict(items), 4, 3), lc.join_groups(base, 4, 3))

    def test_cluster_id_is_stable_and_not_a_proposal_id(self):
        self.assertEqual(lc.cluster_id_for(['a', 'b', 'c']), lc.cluster_id_for(['c', 'b', 'a']))
        self.assertNotEqual(lc.cluster_id_for(['a', 'b']), lp.proposal_id_for('a', 'b'))
        self.assertEqual(len(lc.cluster_id_for(['a'])), 16)


class TestClusterRun(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.vault = build_topic_vault(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_groups_follow_topics_and_investment_is_excluded(self):
        run_clusters(self.vault)
        members = cluster_by_members(self.vault)
        self.assertIn(frozenset({'p0', 'p1', 'p2', 'p3'}), members)
        self.assertIn(frozenset({'y0', 'y1', 'y2', 'y3'}), members)
        self.assertFalse(any('inv1' in m or 't1' in m for m in members))
        for fm in members.values():
            self.assertEqual(fm['status'], 'pending')

    def test_writes_stay_inside_clusters_dir(self):
        before = snapshot(self.vault)
        run_clusters(self.vault)
        added = set(snapshot(self.vault)) - set(before)
        self.assertTrue(added)
        for rel in added:
            self.assertTrue(rel.startswith('LinkCollect/curated/_inbox/clusters/'), rel)
        self.assertEqual({k for k in before if before[k] != snapshot(self.vault).get(k)}, set())

    def test_dry_run_writes_nothing(self):
        before = snapshot(self.vault)
        out = run_clusters(self.vault, '--dry-run')
        self.assertTrue(out.startswith('[dry-run] clusters total=2 new=2'))
        self.assertEqual(snapshot(self.vault), before)

    def test_rerun_is_idempotent_and_byte_stable(self):
        run_clusters(self.vault)
        first = snapshot(self.vault)
        second_out = run_clusters(self.vault)
        self.assertIn('new=0 kept=2', second_out)
        self.assertEqual(snapshot(self.vault), first)

    def test_same_export_gives_identical_clusters(self):
        other = build_topic_vault(Path(tempfile.mkdtemp()))
        run_clusters(self.vault)
        run_clusters(other)
        self.assertEqual(
            (cluster_dir(self.vault) / lc.CLUSTERS_INDEX).read_bytes(),
            (cluster_dir(other) / lc.CLUSTERS_INDEX).read_bytes())

    def test_two_member_groups_are_not_written(self):
        small = build_topic_vault(Path(tempfile.mkdtemp()), pasta=2, python=2, with_investment=False)
        self.assertIn('total=0', run_clusters(small))
        self.assertEqual(cluster_files(small), [])

    def test_bad_arguments_are_refused(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            lc.main(['--vault', str(self.vault), '--min-size', '5', '--max-group', '4'])

    def test_missing_index_is_an_error(self):
        empty = Path(tempfile.mkdtemp()) / 'v'
        empty.mkdir()
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(lc.main(['--vault', str(empty)]), 1)
        self.assertIn('link_clusters error', err.getvalue())


class TestStatusInterplay(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = build_topic_vault(Path(self._tmp.name))
        run_clusters(self.vault)
        self.pasta = frozenset({'p0', 'p1', 'p2', 'p3'})

    def tearDown(self):
        self._tmp.cleanup()

    def path_of(self, members):
        for path in cluster_files(self.vault):
            if frozenset(lp.parse_frontmatter(path.read_text(encoding='utf-8'))['members']) == members:
                return path
        raise AssertionError('no cluster for {}'.format(sorted(members)))

    def test_approved_survives_rerun(self):
        path = self.path_of(self.pasta)
        set_status(path, 'approved')
        run_clusters(self.vault)
        run_clusters(self.vault)
        self.assertEqual(lp.parse_frontmatter(path.read_text(encoding='utf-8'))['status'], 'approved')

    def test_rejected_survives_rerun_and_deletion_is_not_recreated(self):
        path = self.path_of(self.pasta)
        cid = lp.parse_frontmatter(path.read_text(encoding='utf-8'))['cluster_id']
        set_status(path, 'rejected')
        run_clusters(self.vault)
        path.unlink()
        run_clusters(self.vault)
        self.assertFalse(path.exists())
        self.assertEqual(read_index(self.vault)[cid]['status'], 'rejected')

    def test_applied_is_terminal(self):
        path = self.path_of(self.pasta)
        set_status(path, 'applied')
        run_clusters(self.vault)
        self.assertEqual(lp.parse_frontmatter(path.read_text(encoding='utf-8'))['status'], 'applied')
        self.assertEqual(sorted(r['status'] for r in read_index(self.vault).values()), ['applied', 'pending'])

    def test_settled_row_without_file_blocks_recreation(self):
        path = self.path_of(self.pasta)
        cid = lp.parse_frontmatter(path.read_text(encoding='utf-8'))['cluster_id']
        set_status(path, 'approved')
        run_clusters(self.vault)
        path.unlink()
        out = run_clusters(self.vault)
        self.assertIn('skipped_settled=1', out)
        self.assertEqual(read_index(self.vault)[cid]['status'], 'approved')
        self.assertNotIn(cid, [p.stem for p in cluster_files(self.vault)])

    def test_pending_file_is_kept_pending(self):
        path = self.path_of(self.pasta)
        run_clusters(self.vault)
        self.assertEqual(lp.parse_frontmatter(path.read_text(encoding='utf-8'))['status'], 'pending')

    def test_mark_applied_rewrites_only_that_cluster(self):
        path = self.path_of(self.pasta)
        cid = lp.parse_frontmatter(path.read_text(encoding='utf-8'))['cluster_id']
        set_status(path, 'approved')
        lc.mark_applied(self.vault / 'LinkCollect', cid)
        self.assertEqual(lp.parse_frontmatter(path.read_text(encoding='utf-8'))['status'], 'applied')
        self.assertEqual(read_index(self.vault)[cid]['status'], 'applied')


class TestPerformance(unittest.TestCase):
    def test_three_thousand_notes_cluster_under_twenty_seconds(self):
        records, links = {}, {}
        for topic in range(600):
            for k in range(5):
                nid = 'n{:04d}{}'.format(topic, k)
                records[nid] = {'id': nid, 'title': 'topic{} word{}{} 설명'.format(topic, topic, k),
                                'tags': ['tag{}'.format(topic)], 'places': [], 'category': 'food'}
                links[nid] = {'note': 'links/' + nid, 'body': 'topic{} detail{} 내용'.format(topic, k)}
        started = time.time()
        candidates = lp.build_candidates(records, links, lp.DEFAULT_MIN_SCORE, lp.DEFAULT_TOP_K)
        clusters = lc.build_clusters(candidates, lc.DEFAULT_MAX_GROUP, lc.DEFAULT_MIN_SIZE)
        elapsed = time.time() - started
        self.assertLess(elapsed, 20.0, 'clustering took {:.1f}s'.format(elapsed))
        self.assertGreaterEqual(len(clusters), 500)
        self.assertTrue(all(c['size'] <= lc.DEFAULT_MAX_GROUP for c in clusters.values()))


if __name__ == '__main__':
    unittest.main()
