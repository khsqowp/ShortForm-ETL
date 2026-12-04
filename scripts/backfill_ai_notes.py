#!/usr/bin/env python3
"""Budgeted resumable backfill; defaults to prompt-only dry-run."""
import argparse
import fcntl
import json
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_notes
import linkcollect_pipeline as pipeline


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', default=str(ROOT / 'data' / 'linkcollect.sqlite3'))
    parser.add_argument('--limit', type=int, default=10)
    parser.add_argument('--max-cost', type=float, default=0.10)
    parser.add_argument('--sleep', type=float, default=5.0)
    parser.add_argument('--max-attempts', type=int, default=2)
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    if args.limit < 1 or args.max_cost < 0 or args.sleep < 0 or args.max_attempts < 1:
        parser.error('invalid limit, max-cost, sleep, or max-attempts')
    lock = None
    if args.live:
        lock = open(str(Path(args.db).resolve()) + '.ai_notes.lock', 'w')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('another backfill is running')
    db = sqlite3.connect(str(Path(args.db).resolve()) if args.live else 'file:{}?mode=ro'.format(Path(args.db).resolve()), uri=not args.live, timeout=20)
    db.row_factory = sqlite3.Row
    has_notes = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ai_notes'").fetchone()
    if args.live:
        ai_notes.ensure_schema(db)
    note_join = 'LEFT JOIN ai_notes n ON n.job_id=j.id' if has_notes or args.live else ''
    note_cols = {r[1] for r in db.execute('PRAGMA table_info(ai_notes)')} if has_notes else set()
    attempt_clause = ' AND n.attempts < ?' if 'attempts' in note_cols else ''
    note_filter = "(n.job_id IS NULL OR (n.status NOT IN ('done','pending'){}))".format(attempt_clause) if note_join else '1=1'
    params = (args.max_attempts,) if note_join and 'attempts' in note_cols else ()
    rows = db.execute('''SELECT j.id,j.text,a.title,a.category,a.summary,a.cleaned_content,a.completeness_note,
        a.structure_type,a.location_name,a.location_address FROM jobs j JOIN analyses a ON a.job_id=j.id {join}
        WHERE {filter} ORDER BY j.created_at'''.format(join=note_join, filter=note_filter), params).fetchall()
    selected = []
    for row in rows:
        job = dict(row)
        job['category_group'] = ai_notes.job_category_group(db, job['id'])
        kind = ai_notes.note_kind(job.get('category'), job.get('category_group'), job.get('structure_type'))
        content = ai_notes.source_content(job)
        if kind and ai_notes.should_analyze(content, job.get('completeness_note')):
            selected.append((job, kind, content))
            if len(selected) >= args.limit:
                break
    print('count={} max_cost={:.2f}'.format(len(selected), args.max_cost))
    if not args.live:
        for job, kind, content in selected:
            print('\n--- {} ---\n{}'.format(job['id'], ai_notes.build_prompt(kind, job.get('title'), content, job.get('completeness_note'))))
        db.close()
        return
    import linkcollect_app
    config = linkcollect_app.load_env()
    spent = 0.0
    for index, (job, unused_kind, unused_content) in enumerate(selected):
        if spent >= args.max_cost:
            break
        ai_notes.generate(db, job, pipeline.api_json, config)
        row = db.execute('SELECT cost_estimate FROM ai_notes WHERE job_id=?', (job['id'],)).fetchone()
        spent += float(row['cost_estimate'] or 0) if row else 0
        print('{} cost_total={:.6f}'.format(job['id'], spent))
        if spent > args.max_cost:
            break
        if index + 1 < len(selected):
            time.sleep(args.sleep)
    db.close()
    if lock:
        lock.close()


if __name__ == '__main__':
    main()
