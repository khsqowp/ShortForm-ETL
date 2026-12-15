#!/usr/bin/env python3
"""Requeue download_failed jobs through the normal worker queue.

Sets status='received' and analysis_attempts=0 (the same rule the web retry uses).
Dry-run by default; --live is the only mode that writes, and it holds an exclusive lock file.
Take a DB backup before --live (the script prints the command).
"""
import argparse
import fcntl
import os
import re
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from error_classifier import TRANSIENT_CLASSES  # noqa: E402

KNOWN_CLASSES = frozenset(('audience-restricted', 'login-required', 'empty-media', 'unsupported-photo',
    'unsupported-url', 'transient-rate-limit', 'transient-network', 'other', 'unclassified'))
ID_PATTERN = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
DEFAULT_DB = Path(os.environ.get('LINKCOLLECT_DATA_DIR', str(ROOT / 'data'))) / 'linkcollect.sqlite3'


def parse_classes(value):
    """'transient' expands to both transient classes; unknown names are rejected."""
    classes = set()
    for item in (part.strip() for part in value.split(',') if part.strip()):
        if item == 'transient':
            classes |= TRANSIENT_CLASSES
        elif item in KNOWN_CLASSES:
            classes.add(item)
        else:
            raise argparse.ArgumentTypeError('unknown class: ' + item)
    return classes


def parse_ids(value):
    ids = [part.strip() for part in value.split(',') if part.strip()]
    for item in ids:
        if not ID_PATTERN.match(item):
            raise argparse.ArgumentTypeError('invalid job id: ' + item[:20])
    return ids


def download_class(error):
    match = re.match(r'\[([a-z-]+)\]', str(error or ''))
    return match.group(1) if match else 'unclassified'


def select_candidates(db, ids=None, since=None, classes=None, limit=20):
    rows = db.execute('''SELECT j.id, j.url, j.media_path, a.error, a.analyzed_at
        FROM jobs j LEFT JOIN analyses a ON a.job_id=j.id
        WHERE j.status='download_failed' ORDER BY j.created_at''').fetchall()
    selected = []
    for row in rows:
        if not str(row[1] or '').strip() or str(row[2] or ''):
            continue  # nothing to download again, or media already stored
        if ids and row[0] not in ids:
            continue
        if since and str(row[4] or '')[:10] < since:
            continue
        if classes and download_class(row[3]) not in classes:
            continue
        selected.append({'id': row[0], 'class': download_class(row[3]), 'analyzed_at': str(row[4] or ''),
            'error': str(row[3] or '')[:120]})
        if len(selected) >= limit:
            break
    return selected


def requeue(db, job_ids):
    changed = 0
    for job_id in job_ids:
        cursor = db.execute("UPDATE jobs SET status='received', analysis_attempts=0 WHERE id=? AND status='download_failed'", (job_id,))
        changed += cursor.rowcount
    return changed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db', default=str(DEFAULT_DB))
    parser.add_argument('--live', action='store_true', help='write status=received (default: dry-run)')
    parser.add_argument('--ids', type=parse_ids, help='comma-separated job ids')
    parser.add_argument('--since', help='YYYY-MM-DD; analyzed_at on or after this date')
    parser.add_argument('--class', dest='classes', type=parse_classes,
        help='comma-separated download classes; "transient" = transient-rate-limit + transient-network')
    parser.add_argument('--limit', type=int, default=20, help='maximum jobs per run (1-200)')
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= 200:
        parser.error('--limit must be between 1 and 200')
    if args.since:
        try:
            datetime.strptime(args.since, '%Y-%m-%d')
        except ValueError:
            parser.error('--since must be YYYY-MM-DD')

    db_path = Path(args.db).resolve()
    if not db_path.is_file():
        print('DB not found: {}'.format(db_path), file=sys.stderr)
        return 1
    print('Backup before --live: sqlite3 "{0}" ".backup \'{0}.bak-$(date +%Y%m%d%H%M%S)\'"'.format(db_path))

    lock = None
    if args.live:
        lock = open(str(db_path) + '.retry_download.lock', 'w')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('another retry_download_failed run holds the lock', file=sys.stderr)
            return 2
        db = sqlite3.connect(str(db_path), timeout=20)
        db.execute('PRAGMA busy_timeout=20000')
    else:
        db = sqlite3.connect('file:{}?mode=ro'.format(db_path), uri=True, timeout=20)

    try:
        candidates = select_candidates(db, args.ids, args.since, args.classes, args.limit)
        mode = 'LIVE' if args.live else 'DRY-RUN'
        print('[{}] selected {} job(s) (limit {})'.format(mode, len(candidates), args.limit))
        for item in candidates:
            print('  {}  {:<22} {}  {}'.format(item['id'], item['class'], item['analyzed_at'][:19], item['error']))
        if args.live and candidates:
            db.execute('BEGIN IMMEDIATE')
            changed = requeue(db, [item['id'] for item in candidates])
            db.commit()
            print('requeued {} job(s) (status=received, analysis_attempts=0)'.format(changed))
        elif not args.live:
            print('dry-run only; re-run with --live to requeue')
        return 0
    finally:
        db.close()
        if lock is not None:
            lock.close()


if __name__ == '__main__':
    sys.exit(main())
