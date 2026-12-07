#!/usr/bin/env python3
"""Budgeted resumable backfill; defaults to prompt-only dry-run."""
import argparse
import fcntl
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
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
    parser.add_argument('--max-attempts', type=int, default=ai_notes.MAX_ATTEMPTS)
    parser.add_argument('--daily-max', type=int)
    parser.add_argument('--live', action='store_true')
    args = parser.parse_args()
    if args.limit < 1 or args.max_cost < 0 or args.sleep < 0 or args.max_attempts < 1 or (args.daily_max is not None and args.daily_max < 0):
        parser.error('invalid limit, max-cost, sleep, max-attempts, or daily-max')
    lock = None
    if args.live:
        lock = open(str(Path(args.db).resolve()) + '.ai_notes.lock', 'w')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('another backfill is running')
    db = sqlite3.connect(str(Path(args.db).resolve()) if args.live else 'file:{}?mode=ro'.format(Path(args.db).resolve()), uri=not args.live, timeout=20)
    db.row_factory = sqlite3.Row
    if args.live:
        db.execute('PRAGMA busy_timeout=20000')
    has_notes = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ai_notes'").fetchone()
    if args.live:
        ai_notes.ensure_schema(db)
    note_join = 'LEFT JOIN ai_notes n ON n.job_id=j.id' if has_notes or args.live else ''
    note_cols = {r[1] for r in db.execute('PRAGMA table_info(ai_notes)')} if has_notes or args.live else set()
    branches = []
    params = []
    if 'status' in note_cols:
        failed = "(n.status='failed'{} )".format(' AND n.attempts < ?' if 'attempts' in note_cols else '')
        if 'attempts' in note_cols:
            params.append(args.max_attempts)
        branches.append(failed)
        if 'updated_at' in note_cols:
            branches.append("(n.status='pending' AND n.updated_at < ?{})".format(
                ' AND n.attempts < ?' if 'attempts' in note_cols else ''))
            params.append((datetime.now(timezone.utc) - timedelta(seconds=ai_notes.PENDING_RETRY_SECONDS)).isoformat())
            if 'attempts' in note_cols:
                params.append(args.max_attempts)
    if note_join and branches:
        note_filter = '(n.job_id IS NULL OR ({}))'.format(' OR '.join(branches))
    elif note_join:
        note_filter = 'n.job_id IS NULL'
    else:
        note_filter = '1=1'
    rows = db.execute('''SELECT j.id,j.text,a.title,a.category,a.summary,a.cleaned_content,a.completeness_note,
        a.structure_type,a.location_name,a.location_address FROM jobs j JOIN analyses a ON a.job_id=j.id {join}
        WHERE {filter} ORDER BY j.created_at'''.format(join=note_join, filter=note_filter), tuple(params)).fetchall()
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
    config = dict(linkcollect_app.load_env() or {})
    if args.daily_max is not None:
        config['LINKCOLLECT_AI_NOTES_DAILY_MAX'] = args.daily_max
    daily_max, daily_max_usd = ai_notes.daily_limits(config)
    config['LINKCOLLECT_AI_NOTES_DAILY_MAX'] = daily_max
    spent = 0.0
    for index, (job, unused_kind, unused_content) in enumerate(selected):
        if spent >= args.max_cost:
            break
        daily_count, daily_cost = ai_notes.daily_usage(db)
        daily_max, daily_max_usd = ai_notes.daily_limits(config)
        if daily_count >= daily_max or daily_cost >= daily_max_usd:
            print('daily cap reached: attempts={} cost_usd={:.6f} limits={}/${:.2f}'.format(
                daily_count, daily_cost, daily_max, daily_max_usd))
            break
        detail = ai_notes.generate_detail(db, job, pipeline.api_json, config, max_attempts=args.max_attempts)
        if detail.get('cap_reached'):
            print('daily cap reached: attempts={} cost_usd={:.6f} limits={}/${:.2f}'.format(
                detail.get('daily_count', daily_count), detail.get('daily_cost', daily_cost),
                detail.get('daily_max', daily_max), detail.get('daily_max_usd', daily_max_usd)))
            break
        if detail.get('attempted'):
            spent += float(detail.get('cost_estimate') or 0)
        print('{} cost_total={:.6f}'.format(job['id'], spent))
        if spent >= args.max_cost:
            break
        if detail.get('attempted') and index + 1 < len(selected):
            time.sleep(args.sleep)
    db.close()
    if lock:
        lock.close()


if __name__ == '__main__':
    main()
