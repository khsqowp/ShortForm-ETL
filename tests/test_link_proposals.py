import io
import os
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import link_proposals as lp
import obsidian_export
from test_obsidian_export import create_fixture_db, insert_sample_job

parse_frontmatter = lp.parse_frontmatter

FOOD_AI = {'kind': 'food', 'body': '강남 파스타 맛집 가격대와 웨이팅 정리', 'status': 'done'}


def build_vault(root, with_investment=True):
    """Export a synthetic SQLite archive to <root>/vault via obsidian_export and return the vault path."""
    db_path = Path(root) / 'src.sqlite3'
    conn = create_fixture_db(db_path)
    insert_sample_job(conn, 'job-pasta-1', title='서울 파스타 맛집 추천', category='food',
                      tags=['맛집', '파스타'], ai_note=FOOD_AI)
    insert_sample_job(conn, 'job-pasta-2', title='홍대 파스타 맛집', category='food',
                      tags=['맛집', '파스타'], cleaned_content='홍대 파스타 식당 모음')
    insert_sample_job(conn, 'job-py-1', title='asyncio 튜토리얼', category='development',
                      tags=['python', 'async'])
    insert_sample_job(conn, 'job-py-2', title='python asyncio 고급 패턴', category='development',
                      tags=['python', 'async'], ai_note={'kind': 'development', 'body': 'event loop와 coroutine 설명', 'status': 'done'})
    insert_sample_job(conn, 'job-travel', title='여행 준비물', category='travel', tags=['여행'])
    if with_investment:
        insert_sample_job(conn, 'job-invest', title='주식 투자 전략 파스타', category='investment',
                          tags=['맛집', '파스타'])
    conn.close()
    vault = Path(root) / 'vault'
    vault.mkdir()
    obsidian_export.export_vault(str(db_path), str(vault))
    return vault


def snapshot(root):
    """Map every file under root to its bytes."""
    result = {}
    for dirpath, _, filenames in os.walk(str(root)):
        for name in filenames:
            path = Path(dirpath) / name
            result[str(path.relative_to(root))] = path.read_bytes()
    return result


def proposal_files(vault):
    pdir = vault / 'LinkCollect' / 'curated' / '_inbox' / 'proposals'
    return sorted(p for p in pdir.glob('*.md'))


def set_status(path, status):
    text = path.read_text(encoding='utf-8')
    path.write_text(re.sub(r'^status: .*$', 'status: "{}"'.format(status), text, count=1, flags=re.M),
                    encoding='utf-8')


def read_status(path):
    return parse_frontmatter(path.read_text(encoding='utf-8'))['status']


def proposal_by_pair(vault, a_title, b_title):
    for path in proposal_files(vault):
        fm = parse_frontmatter(path.read_text(encoding='utf-8'))
        titles = {fm['a_title'], fm['b_title']}
        if titles == {a_title, b_title}:
            return path, fm
    raise AssertionError('no proposal for {} / {}'.format(a_title, b_title))


class TestLinkProposals(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = lp.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_tokenize_hangul_bigrams_and_words(self):
        tokens = lp.tokenize('서울 파스타 Python')
        self.assertIn('파스', tokens)
        self.assertIn('스타', tokens)
        self.assertIn('서울', tokens)
        self.assertIn('python', tokens)

    def test_refuses_vault_without_index(self):
        empty = self.root / 'empty'
        empty.mkdir()
        code, _, err = self.run_cli('--vault', str(empty))
        self.assertEqual(code, 1)
        self.assertIn('index.jsonl', err)
        self.assertFalse((empty / 'LinkCollect').exists())

    def test_proposals_created_for_similar_pairs_and_investment_excluded(self):
        vault = build_vault(self.root)
        code, out, _ = self.run_cli('--vault', str(vault))
        self.assertEqual(code, 0)
        self.assertIn('new=', out)
        path, fm = proposal_by_pair(vault, '서울 파스타 맛집 추천', '홍대 파스타 맛집')
        self.assertEqual(fm['status'], 'pending')
        self.assertIn('맛집', fm['shared_tags'])
        proposal_by_pair(vault, 'asyncio 튜토리얼', 'python asyncio 고급 패턴')
        for p in proposal_files(vault):
            self.assertNotIn('투자', p.read_text(encoding='utf-8'))
        text = path.read_text(encoding='utf-8')
        self.assertIn('[[links/', text)
        self.assertEqual(text.count('[['), 2)

    def test_deterministic_output_across_fresh_vaults(self):
        outputs = []
        for name in ('first', 'second'):
            root = self.root / name
            root.mkdir()
            vault = build_vault(root)
            self.assertEqual(self.run_cli('--vault', str(vault))[0], 0)
            outputs.append(snapshot(vault / 'LinkCollect' / 'curated'))
        self.assertEqual(outputs[0], outputs[1])
        self.assertTrue(any(k.endswith('proposals.jsonl') for k in outputs[0]))

    def test_rerun_is_idempotent(self):
        vault = build_vault(self.root)
        self.run_cli('--vault', str(vault))
        before = snapshot(vault / 'LinkCollect' / 'curated')
        code, out, _ = self.run_cli('--vault', str(vault))
        self.assertEqual(code, 0)
        self.assertIn('new=0', out)
        self.assertEqual(before, snapshot(vault / 'LinkCollect' / 'curated'))

    def test_writes_only_inside_inbox_proposals(self):
        vault = build_vault(self.root)
        lc = vault / 'LinkCollect'
        before = snapshot(vault)
        self.run_cli('--vault', str(vault))
        path, _ = proposal_by_pair(vault, '서울 파스타 맛집 추천', '홍대 파스타 맛집')
        self.assertTrue(path.exists())
        after = snapshot(vault)
        changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
        self.assertTrue(changed)
        for rel in changed:
            self.assertTrue(rel.startswith(str(Path('LinkCollect/curated/_inbox/proposals')) + os.sep), rel)
        self.assertFalse((lc / 'curated' / 'connections').exists())

    def test_rejected_stays_rejected_even_after_md_deleted(self):
        vault = build_vault(self.root)
        self.run_cli('--vault', str(vault))
        path, _ = proposal_by_pair(vault, '서울 파스타 맛집 추천', '홍대 파스타 맛집')
        set_status(path, 'rejected')
        self.run_cli('--vault', str(vault))
        self.assertEqual(read_status(path), 'rejected')
        pid = parse_frontmatter(path.read_text(encoding='utf-8'))['proposal_id']
        path.unlink()
        code, _, _ = self.run_cli('--vault', str(vault))
        self.assertEqual(code, 0)
        self.assertFalse(path.exists())
        self.assertNotIn(pid, [parse_frontmatter(p.read_text(encoding='utf-8'))['proposal_id']
                               for p in proposal_files(vault)])
        index = (vault / 'LinkCollect' / 'curated' / '_inbox' / 'proposals' / 'proposals.jsonl').read_text(encoding='utf-8')
        self.assertIn('"status": "rejected"', index)
        self.assertIn('"proposal_id": "{}"'.format(pid), index)

    def test_apply_creates_connection_note_and_marks_applied(self):
        vault = build_vault(self.root)
        self.run_cli('--vault', str(vault))
        path, fm = proposal_by_pair(vault, '서울 파스타 맛집 추천', '홍대 파스타 맛집')
        set_status(path, 'approved')
        code, out, _ = self.run_cli('--vault', str(vault), '--apply')
        self.assertEqual(code, 0)
        self.assertIn('created=1', out)
        self.assertEqual(read_status(path), 'applied')
        notes = list((vault / 'LinkCollect' / 'curated' / 'connections').glob('*.md'))
        self.assertEqual(len(notes), 1)
        text = notes[0].read_text(encoding='utf-8')
        data = parse_frontmatter(text)
        self.assertIs(data['ai_augmented'], True)
        self.assertIn('[[links/', text)
        self.assertIn('<!-- link-proposals:begin {} -->'.format(fm['proposal_id']), text)

    def test_apply_never_overwrites_user_text(self):
        vault = build_vault(self.root)
        self.run_cli('--vault', str(vault))
        path, fm = proposal_by_pair(vault, '서울 파스타 맛집 추천', '홍대 파스타 맛집')
        set_status(path, 'approved')
        conn_dir = vault / 'LinkCollect' / 'curated' / 'connections'
        conn_dir.mkdir(parents=True)
        user_text = '# 내 메모\n\n직접 쓴 문장. 절대 지워지면 안 됨.\n'
        target = conn_dir / (lp.connection_path(vault / 'LinkCollect', fm).name)
        target.write_text(user_text, encoding='utf-8')
        self.run_cli('--vault', str(vault), '--apply')
        text = target.read_text(encoding='utf-8')
        self.assertIn(user_text.rstrip('\n'), text)
        self.assertIn('ai_augmented: true', text)
        self.assertEqual(text.count('<!-- link-proposals:begin {} -->'.format(fm['proposal_id'])), 1)
        # Re-applying (e.g. status reset to approved by the user) must not duplicate the AI section.
        set_status(path, 'approved')
        self.run_cli('--vault', str(vault), '--apply')
        again = target.read_text(encoding='utf-8')
        self.assertEqual(again.count('<!-- link-proposals:begin {} -->'.format(fm['proposal_id'])), 1)
        self.assertIn(user_text.rstrip('\n'), again)

    def test_dry_run_writes_nothing(self):
        vault = build_vault(self.root)
        before = snapshot(vault)
        code, out, _ = self.run_cli('--vault', str(vault), '--dry-run')
        self.assertEqual(code, 0)
        self.assertIn('[dry-run]', out)
        self.assertEqual(before, snapshot(vault))
        self.run_cli('--vault', str(vault))
        path, _ = proposal_by_pair(vault, '서울 파스타 맛집 추천', '홍대 파스타 맛집')
        set_status(path, 'approved')
        before_apply = snapshot(vault)
        self.run_cli('--vault', str(vault), '--apply', '--dry-run')
        self.assertEqual(before_apply, snapshot(vault))



if __name__ == '__main__':
    unittest.main()
