import fcntl
import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import scripts.retry_download_failed as retry


def make_db(path):
    db = sqlite3.connect(str(path))
    db.executescript('''
        CREATE TABLE jobs (id TEXT PRIMARY KEY, url TEXT, media_path TEXT, status TEXT,
            analysis_attempts INTEGER DEFAULT 0, created_at TEXT);
        CREATE TABLE analyses (job_id TEXT PRIMARY KEY, status TEXT, error TEXT, analyzed_at TEXT);
    ''')
    rows = [
        ('t1', 'https://a.test/1', '', 'download_failed', 2, '2026-12-01', '[transient-network] x | raw: y', '2026-12-01T00:00:00+00:00'),
        ('t2', 'https://a.test/2', '', 'download_failed', 1, '2026-12-02', '[transient-rate-limit] x | raw: y', '2026-12-10T00:00:00+00:00'),
        ('l1', 'https://a.test/3', '', 'download_failed', 0, '2026-12-03', '[login-required] x | raw: y', '2026-12-11T00:00:00+00:00'),
        ('o1', 'https://a.test/4', '', 'download_failed', 0, '2026-12-04', 'old message', '2026-12-12T00:00:00+00:00'),
        ('nourl', '', '', 'download_failed', 0, '2026-12-05', '[other] x', '2026-12-12T00:00:00+00:00'),
        ('done', 'https://a.test/6', '', 'analyzed', 0, '2026-12-06', '', '2026-12-12T00:00:00+00:00'),
    ]
    for job_id, url, media, status, attempts, created, error, analyzed in rows:
        db.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?)', (job_id, url, media, status, attempts, created))
        db.execute('INSERT INTO analyses VALUES (?,?,?,?)', (job_id, 'download_failed', error, analyzed))
    db.commit()
    db.close()


def statuses(path):
    db = sqlite3.connect(str(path))
    try:
        return dict(db.execute('SELECT id, status || ":" || analysis_attempts FROM jobs').fetchall())
    finally:
        db.close()


class RetryDownloadFailedTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'linkcollect.sqlite3'
        make_db(self.db_path)

    def tearDown(self):
        self._tmp.cleanup()

    def run_main(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = retry.main(['--db', str(self.db_path)] + list(argv))
        return code, out.getvalue()

    def test_dry_run_is_default_and_does_not_write(self):
        before = statuses(self.db_path)
        code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn('DRY-RUN', out)
        self.assertIn('Backup before --live', out)
        self.assertEqual(statuses(self.db_path), before)
        self.assertNotIn('https://', out)

    def test_live_requeues_only_transient_by_class_filter(self):
        code, out = self.run_main('--live', '--class', 'transient')
        self.assertEqual(code, 0)
        after = statuses(self.db_path)
        self.assertEqual(after['t1'], 'received:0')
        self.assertEqual(after['t2'], 'received:0')
        self.assertEqual(after['l1'], 'download_failed:0')
        self.assertEqual(after['o1'], 'download_failed:0')
        self.assertEqual(after['nourl'], 'download_failed:0')
        self.assertEqual(after['done'], 'analyzed:0')
        self.assertIn('requeued 2 job(s)', out)

    def test_ids_and_since_and_limit_filters(self):
        code, _ = self.run_main('--live', '--ids', 'l1,o1,t1', '--since', '2026-12-10', '--limit', '1')
        self.assertEqual(code, 0)
        after = statuses(self.db_path)
        self.assertEqual(after['l1'], 'received:0')
        self.assertEqual(after['o1'], 'download_failed:0')
        self.assertEqual(after['t1'], 'download_failed:2')

    def test_unclassified_and_explicit_class_filters(self):
        self.assertEqual(retry.parse_classes('unclassified'), {'unclassified'})
        self.assertEqual(retry.parse_classes('transient,login-required'),
            {'transient-rate-limit', 'transient-network', 'login-required'})
        code, _ = self.run_main('--live', '--class', 'unclassified')
        self.assertEqual(statuses(self.db_path)['o1'], 'received:0')

    def test_invalid_arguments_are_rejected(self):
        with self.assertRaises(SystemExit):
            self.run_main('--limit', '0')
        with self.assertRaises(SystemExit):
            self.run_main('--class', 'bogus')
        with self.assertRaises(SystemExit):
            self.run_main('--ids', 'bad id!')
        with self.assertRaises(SystemExit):
            self.run_main('--since', '2026/12/01')

    def test_live_refuses_when_another_run_holds_lock(self):
        lock = open(str(self.db_path) + '.retry_download.lock', 'w')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            code, _ = self.run_main('--live', '--class', 'transient')
        finally:
            lock.close()
        self.assertEqual(code, 2)
        self.assertEqual(statuses(self.db_path)['t1'], 'download_failed:2')

    def test_missing_db_exits_without_creating_file(self):
        missing = Path(self._tmp.name) / 'nope.sqlite3'
        out = io.StringIO()
        with redirect_stdout(out):
            code = retry.main(['--db', str(missing), '--live'])
        self.assertEqual(code, 1)
        self.assertFalse(missing.exists())


if __name__ == '__main__':
    unittest.main()
